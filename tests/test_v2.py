"""Wersja 2.0: poprawność liczb, karta pozycji, dywidendy, kod odzyskiwania, sesje i komunikaty błędów."""
import io

import numpy as np
import pandas as pd
import pytest

from core import dividends as D
from core.position import trades
from data.cache import Cache
from data.sample_generator import ensure_sample
from data.synthetic import SyntheticMarket, SyntheticMarketData
from data.xtb_parser import CASH_OUT, CLOSED_OUT, OPEN_OUT, XTBExport, _empty
from server import blocks as B
from server.context import build_context
from server.screens import SCREENS, Params
from server.widget import live_value, widget_text
from server.accounts import Accounts, AuthError
from server.db import Database
from server.sessions import MAX_PER_OWNER, SessionStore
from tests.helpers import TEST_KEY, TEST_SALT, authed_client
from tests.test_auth import PG, _fresh_pg
from tests.test_server import strict_json


def _upload(c):
    r = c.post("/api/session", data={"files": (io.BytesIO(open(ensure_sample(), "rb").read()), "eksport.xlsx")}, content_type="multipart/form-data")
    assert r.status_code == 201, r.get_data(as_text=True)[:300]
    return r.get_json()["sid"]


def _ctx(c, sid):
    return c.application.extensions["sessions"]._data[sid][0]


# --------------------------------------------------------------------------- liczby

class ScaledSource(SyntheticMarketData):
    """AAPL w innej skali niż transakcje w raporcie (np. split 10:1 po dacie eksportu)."""
    def price_history(self, row, start, end):
        d = super().price_history(row, start, end)
        return d.assign(close=d["close"] / 10) if row["symbol"] == "AAPL.US" else d

    def quotes_ext(self, tickers, hint=None):
        px = float(self.market.asset("AAPL.US", "USA")["close"].iloc[-1]) / 10
        out = {}
        for k, v in hint.items():
            p = px if k == "AAPL" else v
            out[k] = {"price": p, "ref": p, "close": p, "session": None, "time": None}
        return out


def test_live_value_survives_split_or_unit_change_in_price_source():
    c = authed_client(lambda demo: ScaledSource())
    sid = _upload(c)
    d = c.get(f"/api/session/{sid}/live").get_json()
    assert d["value"] == pytest.approx(d["value_at_report"], abs=1)              # ceny się nie zmieniły, więc wartość też nie


def test_close_fetched_during_session_is_refreshed_next_day(monkeypatch):
    import data.cache as dc
    cache, calls = Cache(":memory:"), []

    def fetch(s, e):
        calls.append(str(e.date()))
        return pd.DataFrame({"close": [float(len(calls))]}, index=[pd.Timestamp("2026-12-21")]), "test"
    clock = {"t": pd.Timestamp("2026-12-21 19:00", tz="UTC").timestamp()}        # w USA trwa sesja
    monkeypatch.setattr(dc.time, "time", lambda: clock["t"])
    cache.cached_fetch("px", "A", "2026-12-21", "2026-12-21", fetch)
    clock["t"] = pd.Timestamp("2026-12-22 06:30", tz="UTC").timestamp()
    out = cache.cached_fetch("px", "A", "2026-12-21", "2026-12-22", fetch)
    assert len(calls) == 2 and float((out[0] if isinstance(out, tuple) else out)["close"].iloc[-1]) == 2.0


def test_day_change_is_the_same_on_list_and_overview_when_currency_moves():
    class FxMove(SyntheticMarketData):
        def quotes_ext(self, tickers, hint=None):
            return {k: {"price": v * (1.02 if k.endswith("=X") else 1.0), "ref": v, "close": v, "session": None, "time": None}
                    for k, v in hint.items()}
    c = authed_client(lambda demo: FxMove())
    sid = _upload(c)
    live = c.get(f"/api/session/{sid}/live").get_json()
    out = strict_json(c.get(f"/api/session/{sid}/screen/companies-list"))
    rows = next(b for b in out["blocks"] if b["kind"] == "section")["blocks"][0]["rows"]
    assert live["change"] > 100                                                  # sam ruch dolara i euro
    assert sum(r["day"] for r in rows) == pytest.approx(live["change"], abs=1)


# --------------------------------------------------------------------------- karta pozycji i dywidendy

def test_position_card_parts_sum_up_and_match_engine():
    c = authed_client()
    sid = strict_json(c.post("/api/session", data={"demo": "1"}))["sid"]
    ctx = _ctx(c, sid)
    total = 0.0
    for sym in ctx.pf_full.qty.columns:
        out = strict_json(c.get(f"/api/session/{sid}/screen/position?symbol={sym}"))
        parts = next(b for b in out["blocks"] if b["kind"] == "metrics" and b["title"] == "Skąd wziął się wynik")["items"]
        assert parts[0]["value"] == pytest.approx(sum(p["value"] for p in parts[1:]), abs=0.02), sym
        total += parts[0]["value"]
    c0 = ctx.export_full().cash
    interest = float(c0.loc[c0["kind"].isin(["INTEREST", "INTEREST_TAX"]), "amount"].sum())     # odsetki od gotówki nie należą do żadnej pozycji
    assert total + interest == pytest.approx(ctx.pf_full.total_pnl(), abs=0.5)
    gone = strict_json(c.get(f"/api/session/{sid}/screen/position?symbol=NIE.MA"))
    assert gone["blocks"][0]["text"].replace("\u00a0", " ").startswith("Nie ma takiej pozycji")


def test_position_trades_rebuild_open_quantity():
    c = authed_client()
    sid = strict_json(c.post("/api/session", data={"demo": "1"}))["sid"]
    ctx = _ctx(c, sid)
    for sym in ctx.pf_full.qty.columns:
        t = trades(ctx.export_raw.open, ctx.export_raw.closed, sym)
        net = (t["qty"] * np.where(t["side"] == "BUY", 1, -1)).sum()
        assert net == pytest.approx(ctx.pf_full.qty[sym].iloc[-1], abs=1e-6), sym


def _cash(rows):
    return pd.DataFrame(rows, columns=["kind", "time", "symbol", "amount", "comment"]).assign(time=lambda d: pd.to_datetime(d["time"]))


def test_dividend_tax_booked_later_joins_its_payment():
    pay = D.payments(_cash([
        ("DIVIDEND", "2026-03-10 10:00", "A.US", 100.0, "A.US USD 0.5000/ SHR"), ("WHT", "2026-03-12 09:00", "A.US", -15.0, "WHT 15%"),
        ("DIVIDEND", "2026-06-10 10:00", "A.US", 100.0, "A.US USD 0.5000/ SHR"), ("WHT", "2026-08-30 09:00", "A.US", -3.0, "korekta"),
        ("DEPOSIT", "2026-06-10 10:00", "", 999.0, "")]))
    assert pay["net"].tolist() == [85.0, 100.0, -3.0] and pay["per_share"].iloc[0] == 0.5
    assert D.monthly(pay, "2026-08-31", 6).tolist() == [85.0, 0.0, 0.0, 100.0, 0.0, -3.0]


def test_dividend_forecast_scales_to_current_quantity():
    days = pd.date_range("2026-01-01", "2026-12-01", freq="D")
    qty = pd.DataFrame({"A.US": np.where(days < "2026-06-01", 10.0, 30.0), "B.US": np.where(days < "2026-06-01", 5.0, 0.0)}, index=days)
    pay = D.payments(_cash([("DIVIDEND", "2026-03-10", "A.US", 100.0, ""), ("DIVIDEND", "2026-03-10", "B.US", 50.0, "")]))
    f = D.forecast(pay, qty.iloc[-1], qty, days[-1])
    assert f.to_dict() == {"A.US": 300.0}                                        # trzy razy więcej sztuk; sprzedane B się nie liczy


# --------------------------------------------------------------------------- kod odzyskiwania

IV16 = "A" * 16
REC = {"salt": "11" * 16, "recovery_key": "ee" * 32, "iv": "AAAAAAAAAAAAAAAA", "data": "QUJDRA=="}


@pytest.fixture(params=["sqlite"] + (["postgres"] if PG else []))
def account(request, tmp_path):
    acc = Accounts(Database(str(tmp_path / "a.sqlite") if request.param == "sqlite" else _fresh_pg()), secret="s", setup_code="")
    yield acc, acc.register("ola", TEST_KEY, TEST_SALT)["user"]["id"]
    acc.db.close()


def test_recovery_needs_password_to_create_and_code_to_use(account):
    acc, uid = account
    with pytest.raises(AuthError):
        acc.set_recovery(uid, "00" * 32, **REC)
    assert acc.set_recovery(uid, TEST_KEY, **REC)["recovery"] is True
    stored = str(dict(acc.db.one("SELECT * FROM recovery WHERE user_id = ?", (uid,))))
    assert REC["recovery_key"] not in stored                                     # serwer trzyma tylko scrypt
    with pytest.raises(AuthError):
        acc.recovery_open("ola", "00" * 32)
    acc.vault_put(uid, "prefs", "AAAAAAAAAAAAAAAA", "QUJD")
    got = acc.recovery_open("ola", REC["recovery_key"])
    assert got["data"] == REC["data"] and [i["key"] for i in got["items"]] == ["prefs"]


def test_recovery_reset_is_single_use_logs_out_others_and_requires_full_vault(account):
    acc, uid = account
    old = acc._new_token(uid, "stary telefon")
    acc.vault_put(uid, "prefs", "AAAAAAAAAAAAAAAA", "QUJD")
    acc.set_recovery(uid, TEST_KEY, **REC)
    with pytest.raises(AuthError):                                               # brakujący element sejfu = nic się nie zmienia
        acc.recovery_reset("ola", REC["recovery_key"], "aa" * 32, "22" * 16, [])
    assert acc.has_recovery(uid)
    out = acc.recovery_reset("ola", REC["recovery_key"], "aa" * 32, "22" * 16, [{"key": "prefs", "iv": "AAAAAAAAAAAAAAAA", "data": "WFla"}])
    assert out["token"] and out["user"]["recovery"] is False and out["user"]["devices"] == 1
    assert acc.db.one("SELECT data FROM vault_items WHERE user_id = ?", (uid,))["data"] == "WFla"
    acc.login("ola", "aa" * 32)
    for stale in (lambda: acc.recovery_open("ola", REC["recovery_key"]), lambda: acc.login("ola", TEST_KEY)):
        with pytest.raises(AuthError):
            stale()
    assert old


def test_recovery_does_not_reveal_accounts_and_survives_password_lockout(account):
    acc, uid = account
    fake = acc.recovery_params("ola")["salt"]
    assert fake == acc.recovery_params("ola")["salt"] and len(fake) == 32 and acc.recovery_params("nikt")["salt"] != fake
    acc.set_recovery(uid, TEST_KEY, **REC)
    # ktoś obcy zablokował logowanie złymi hasłami: właściciel z kodem i tak odzyska konto
    for _ in range(6):
        with pytest.raises(AuthError):
            acc.login("ola", "00" * 32, ip="6.6.6.6")
    with pytest.raises(AuthError) as e:
        acc.login("ola", TEST_KEY)
    assert e.value.status == 429 and acc.recovery_open("ola", REC["recovery_key"])["data"] == REC["data"]

    def statuses(name, ip):
        out = []
        for _ in range(32):
            with pytest.raises(AuthError) as e:
                acc.recovery_open(name, "00" * 32, ip=ip)
            out.append(e.value.status)
        return out
    assert statuses("ola", "1.1.1.1") == statuses("nikt", "2.2.2.2")            # tak samo dla konta z kodem i nieistniejącego
    assert statuses("ola", "1.1.1.1")[-1] == 429


def test_password_change_revokes_every_older_session_and_its_writes(account):
    """Karta otwarta przed zmianą hasła ma stary klucz: jej zapis zablokowałby cały sejf."""
    acc, uid = account
    token = acc._new_token(uid, "karta A")
    acc.vault_put(uid, "prefs", IV16, "QUJD")
    who = acc.authenticate(token)
    out = acc.change_password(uid, TEST_KEY, "aa" * 32, "22" * 16, [{"key": "prefs", "iv": IV16, "data": "WFla"}], who["token_hash"])
    assert acc.authenticate(token) is None and acc.authenticate(out["token"])["id"] == uid
    with pytest.raises(AuthError) as e:                                          # zapis, który przeszedł logowanie tuż przed zmianą
        acc.vault_put(uid, "prefs", IV16, "c3Rhcnk=", who["token_hash"])
    assert e.value.status == 401 and acc.vault_list(uid)[0]["data"] == "WFla"


def test_full_vault_fits_in_one_request():
    from server import accounts, app
    assert accounts.MAX_USER_BYTES < app.MAX_UPLOAD_MB * 1024 * 1024 * 0.95      # inaczej nie da się zmienić hasła ani odzyskać konta


def test_recovery_endpoints_work_without_login_but_creating_requires_it():
    c = authed_client()
    r = c.post("/api/auth/recovery", json={"auth_key": TEST_KEY, **REC})
    assert r.status_code == 200 and r.get_json()["recovery"] is True
    anon = {"HTTP_AUTHORIZATION": ""}
    assert c.post("/api/auth/recovery", json={"auth_key": TEST_KEY, **REC}, environ_overrides=anon).status_code == 401
    p = c.get("/api/auth/recovery/params?u=tester", environ_overrides=anon).get_json()
    assert p["salt"] == REC["salt"]
    o = c.post("/api/auth/recovery/open", json={"username": "tester", "recovery_key": REC["recovery_key"]}, environ_overrides=anon)
    assert o.status_code == 200 and o.get_json()["items"] == []
    n = c.post("/api/auth/recovery/reset", environ_overrides=anon,
               json={"username": "tester", "recovery_key": REC["recovery_key"], "new_auth_key": "ab" * 32, "new_salt": "33" * 16, "items": []})
    assert n.status_code == 200 and n.get_json()["token"]
    assert c.get("/api/auth/me").status_code == 401                              # poprzednie urządzenie wylogowane


# --------------------------------------------------------------------------- sesje i błędy

def test_sessions_of_one_owner_do_not_pile_up():
    st = SessionStore()
    other = st.put("x", owner="b")
    sids = [st.put(i, owner="a") for i in range(5)]
    assert [s for s in sids if st.get(s, "a") is not None] == sids[-MAX_PER_OWNER:] and st.get(other, "b") == "x"


def test_unexpected_error_does_not_leak_details(monkeypatch):
    import server.app as app_mod
    c = authed_client()
    sid = strict_json(c.post("/api/session", data={"demo": "1"}))["sid"]
    monkeypatch.setitem(app_mod.SCREENS, "tax", lambda ctx, p: 1 / 0)
    c.application.config["PROPAGATE_EXCEPTIONS"] = False
    r = c.get(f"/api/session/{sid}/screen/tax")
    assert r.status_code == 500 and "division" not in r.get_data(as_text=True) and "Spróbuj ponownie" in r.get_json()["error"]


# --------------------------------------------------------------------------- przypadki z niezależnego audytu

MK, DAY, D0 = SyntheticMarket(), "2026-11-06", "2025-06-02"


def px(sym, day):
    return float(MK.asset(sym, None)["close"].loc[:day].iloc[-1])


def op(sym, vol, day, side="BUY"):
    return dict(position="1", symbol=sym, type=side, volume=float(vol), open_time=pd.Timestamp(day) + pd.Timedelta(hours=12),
                open_price=px(sym, day), market_price=px(sym, DAY), purchase_value=0.0, margin=0.0, commission=0.0, swap=0.0, rollover=0.0,
                gross_pl=np.nan, comment="")


def cash(kind, day, amount, sym="", comment=""):
    return dict(id="x", type_raw=kind, kind=kind, time=pd.Timestamp(day) + pd.Timedelta(hours=11), comment=comment, symbol=sym, amount=float(amount))


def ctx_of(opens=(), moves=(), provider=None, **kw):
    def frame(rows, cols):
        return pd.DataFrame(list(rows), columns=cols) if rows else _empty(cols)
    e = XTBExport(open=frame(opens, OPEN_OUT), closed=_empty(CLOSED_OUT), cash=frame([cash("DEPOSIT", D0, 200000), *moves], CASH_OUT),
                  as_of=pd.Timestamp(DAY), currency="PLN", original_currency="PLN", account="111")
    return build_context([], parsed=[e], provider=provider or Moved({}), **kw)


def scr(ctx, name, **params):
    B.set_currency(ctx.base)
    out = B.jsonable(SCREENS[name](ctx, Params(params)))
    return out["blocks"], " ".join(str(b.get("text") or "") + " " + str(b.get("sub") or "") for b in out["blocks"]).replace("\u00a0", " ")


class Moved(SyntheticMarketData):
    """Bieżące notowania = zamknięcie x mnożnik z `moves` (0 = brak notowania)."""
    def __init__(self, moves, divide=()):
        super().__init__(MK)
        self.moves, self.divide = moves, divide

    def price_history(self, row, start, end):
        d = super().price_history(row, start, end)
        return d.assign(close=d["close"] / 10) if row["symbol"] in self.divide else d

    def quotes_ext(self, tickers, hint=None):
        return {k: {"price": v * self.moves.get(k, 1.0), "ref": v, "close": v, "session": None, "time": None}
                for k, v in hint.items() if self.moves.get(k, 1.0)}


def test_currency_moves_cfd_result_not_its_nominal():
    c = ctx_of([op("US500", 1, "2026-11-02")], provider=Moved({"USDPLN=X": 1.01}))
    result, nominal = float(c.pf_full.value["US500"].iloc[-1]), float(c.pf_full.exposure["US500"].iloc[-1])
    live = live_value(c)
    assert live["value_at_report"] == pytest.approx(float(c.pf_full.equity.iloc[-1]), abs=0.01)
    assert live["change"] == pytest.approx(0.01 * result, abs=0.5) and abs(live["change"]) < 0.01 * abs(nominal) / 5
    assert live["positions"][0]["day"] == pytest.approx(live["change"], abs=0.5)
    assert "USDPLN=X*" in widget_text(c)["text"]                                # widżet liczy tak samo


def test_cash_in_other_currency_moves_even_without_positions_in_it():
    c = ctx_of([op("AAPL.US", 1, D0)], base="USD", provider=Moved({"PLNUSD=X": 1.02}))
    assert live_value(c)["change"] == pytest.approx(0.02 * float(c.pf_full.cash.iloc[-1]), rel=0.02)


def test_since_purchase_survives_split_in_price_source():
    normal, split = (ctx_of([op("AAPL.US", 100, D0)], provider=Moved({}, divide=d)) for d in ((), ("AAPL.US",)))
    note = [next(m["note"] for b in scr(c, "position", symbol="AAPL.US")[0] if b["kind"] == "metrics" for m in b["items"]
                 if m["label"] == "Średnia cena zakupu") for c in (normal, split)]
    assert note[0] == note[1] and note[0].startswith("+")


def test_both_sides_of_a_cfd_open_at_once():
    c = ctx_of([op("GOLD", 1, D0), op("GOLD", 1, "2026-06-01", "SELL")])
    assert "znoszą się" in scr(c, "position", symbol="GOLD")[1] and "znoszą się" in scr(c, "overview")[1]
    assert "Pozycja zamknięta" not in scr(c, "position", symbol="GOLD")[1]
    lst = next(b for b in scr(c, "companies-list")[0] if b["kind"] == "holdings")
    assert "znoszą" in lst["items"][0]["sub"]
    from core.companies import avg_open_price
    c = ctx_of([op("GOLD", 3, D0), op("GOLD", 1, "2026-06-01", "SELL")])
    assert avg_open_price(c.export_raw.open)["GOLD"] == pytest.approx(px("GOLD", D0))     # nie poza zakresem obu cen


def test_overview_risk_does_not_follow_analysis_period():
    var = [next(m["value"] for b in scr(ctx_of([op("AAPL.US", 100, D0)], until=u), "overview")[0] if b["kind"] == "metrics"
                for m in b["items"] if m["label"].startswith("VaR")) for u in ("", "2026-01-30")]
    assert var[0] == pytest.approx(var[1])


def test_missing_quotes_are_not_shown_as_a_flat_day():
    class Broken(Moved):
        def price_history(self, row, start, end):
            if row["symbol"] == "KO.US":
                raise RuntimeError("brak danych")
            return super().price_history(row, start, end)
    c = ctx_of([op("KO.US", 10, D0), op("AAPL.US", 1, D0)], provider=Broken({"KO": 0}))
    items = {i["name"]: i for b in scr(c, "companies-list")[0] if b["kind"] == "holdings" for i in b["items"]}
    ko = next(v for k, v in items.items() if "Coca" in k)
    assert ko["change"] is None and "bez notowań" in ko["sub"]
    todo = next(b for b in scr(c, "overview")[0] if b["kind"] == "attention")["items"]
    assert any("nie podało notowań: KO.US" in i["title"] for i in todo)


def test_manual_positions_alone_are_valued_until_today():
    m = [dict(exchange="US", ticker="AAPL", qty=10, price=px("AAPL.US", D0), date=D0)]
    c = ctx_of([op("PKN.PL", 10, D0)], manual=m, accounts=["Ręczne USD"], today=DAY)
    assert c.pf_full.as_of == pd.Timestamp(DAY) and len(c.pf_full.dates) > 300
    todo = [b for b in scr(c, "overview")[0] if b["kind"] == "attention"]
    assert not any("Eksport" in i["title"] for b in todo for i in b["items"])


def test_dividend_forecast_when_shares_were_bought_just_before_payout():
    rate = float(MK.fx["USD"].loc[:"2026-10-01"].iloc[-1])
    paid = cash("DIVIDEND", "2026-10-01", 100 * 0.5 * rate, "KO.US", "KO.US USD 0.5000/ SHR")
    c = ctx_of([op("KO.US", 1, "2026-01-12"), op("KO.US", 99, "2026-09-13")], [paid])
    f = D.forecast(c.dividends(), c.pf_full.qty.iloc[-1], c.pf_full.qty, c.pf_full.as_of, c.market.fx)
    assert f["KO.US"] == pytest.approx(paid["amount"], rel=0.01)                 # było: sto razy za dużo
    late = cash("DIVIDEND", "2026-10-01", 1 * 0.5 * rate, "KO.US", "KO.US USD 0.5000/ SHR")       # 99 sztuk kupionych już bez prawa do dywidendy
    c = ctx_of([op("KO.US", 1, "2026-01-12"), op("KO.US", 99, "2026-09-25")], [late])
    f = D.forecast(c.dividends(), c.pf_full.qty.iloc[-1], c.pf_full.qty, c.pf_full.as_of, c.market.fx)
    assert f["KO.US"] == pytest.approx(100 * late["amount"], rel=0.01)


def test_dividend_bars_add_up_to_headline_and_respect_cfd_switch():
    moves = [cash("DIVIDEND", "2025-11-14", 100, "KO.US"), cash("DIVIDEND", "2026-03-02", 500, "KO.US"), cash("DIVIDEND", "2026-03-02", 41, "US500")]
    opens = [op("KO.US", 10, D0), op("US500", 0.1, D0)]
    for kw, total in (({}, 641.0), ({"exclude_cfd": True}, 600.0)):
        blocks, text = scr(ctx_of(opens, moves, **kw), "perf-dividends")
        bars = next(b for b in blocks if b["kind"] == "chart")["chart"]["series"][0]["values"]
        assert sum(bars) == pytest.approx(total) and f"{total:.0f} zł po podatku u źródła" in text


def test_annual_rate_waits_for_a_year_of_history():
    e = ctx_of([op("AAPL.US", 100, D0)])
    young = build_context([], parsed=[XTBExport(open=pd.DataFrame([op("AAPL.US", 100, "2026-11-02")], columns=OPEN_OUT), closed=_empty(CLOSED_OUT),
                          cash=pd.DataFrame([cash("DEPOSIT", "2026-11-02", 200000)], columns=CASH_OUT), as_of=pd.Timestamp(DAY),
                          currency="PLN", original_currency="PLN", account="1")], provider=Moved({}))
    for c, known in ((e, True), (young, False)):
        m = next(m for b in scr(c, "overview")[0] if b["kind"] == "metrics" for m in b["items"] if "CAGR" in m["label"])
        assert (m["value"] is not None) is known


def test_friday_price_fetched_during_session_is_refreshed_on_saturday(monkeypatch):
    import data.cache as dc
    cache, calls, clock = Cache(":memory:"), [], {"t": 0.0}
    monkeypatch.setattr(dc.time, "time", lambda: clock["t"])

    def fetch(s, e):
        calls.append(1)
        return pd.DataFrame({"close": [float(len(calls))]}, index=[pd.Timestamp("2026-12-18")]), "test"
    for when, expected in (("2026-12-18 15:00", 1), ("2026-12-18 16:00", 1), ("2026-12-19 09:00", 2), ("2026-12-20 09:00", 2)):
        clock["t"] = pd.Timestamp(when, tz="UTC").timestamp()
        cache.cached_fetch("px", "A", "2026-12-18", "2026-12-18", fetch)
        assert len(calls) == expected, when


def test_closed_positions_are_reachable_from_the_list():
    c = authed_client()
    sid = strict_json(c.post("/api/session", data={"demo": "1"}))["sid"]
    out = strict_json(c.get(f"/api/session/{sid}/screen/companies-list"))
    sec = next(b for b in out["blocks"] if b["kind"] == "section" and b["title"].startswith("Zamknięte pozycje"))
    first = sec["blocks"][0]["items"][0]
    card = strict_json(c.get(f"/api/session/{sid}/screen/position?symbol={first['to'].split('/')[-1]}"))
    result = next(b for b in card["blocks"] if b["kind"] == "metrics")["items"][0]["value"]
    assert card["blocks"][0]["text"].startswith("Pozycja zamknięta") and result == pytest.approx(first["value"], abs=0.01)


def test_gain_on_capital_counts_profit_not_deposits():
    from core.performance import gain_on_capital
    d = pd.date_range("2026-01-01", periods=5)
    #        wpłata 1000 | zysk 100 | wpłata 1000 | wypłata 1500 | zysk 100
    eq = pd.Series([1000.0, 1100.0, 2100.0, 600.0, 700.0], d)
    fl = pd.Series([1000.0, 0.0, 1000.0, -1500.0, 0.0], d)
    assert gain_on_capital(eq, fl).round(6).tolist() == [0.0, 0.1, 0.05, 0.05, 0.1]
    assert gain_on_capital(eq * 0, fl * 0).isna().all()


def test_overview_gain_chart_matches_headline_profit():
    ctx = ctx_of([op("AAPL.US", 5, D0)])
    blocks, _ = scr(ctx, "overview")
    b = next(x for x in blocks if x.get("title") == "Ile naprawdę zarabiam")
    pf = ctx.pf
    assert b["chart"]["series"][0]["values"][-1] == pytest.approx(pf.total_pnl() / pf.invested_capital(), abs=1e-4)
    names = lambda **kw: [s["name"] for s in next(x for x in scr(ctx, "overview", **kw)[0] if x.get("title") == "Ile naprawdę zarabiam")["chart"]["series"]]
    assert names() == ["Twój portfel", "MSCI World ETF (w PLN)", "Nasdaq 100 (w PLN)"]
    assert names(bench="NDX") == ["Twój portfel", "Nasdaq 100 (w PLN)"]            # bez dwóch takich samych linii
    assert [len(v) for v in b["chart"]["gain"]["levels"]] == [len(b["chart"]["x"])] * 2


def test_same_flows_in_index():
    from core.performance import same_flows
    d = pd.date_range("2026-01-01", periods=4)
    r = pd.Series([0.0, 0.1, 0.0, -0.5], d)
    assert same_flows(r, pd.Series([1000.0, 0.0, 500.0, 0.0], d)).round(6).tolist() == [1000.0, 1100.0, 1600.0, 800.0]
    out = same_flows(r, pd.Series([1000.0, 0.0, -1500.0, 0.0], d))               # wypłacono więcej, niż dałby indeks
    assert out.notna().tolist() == [True, True, False, False]


def test_own_portfolio_equals_index_with_same_flows_when_returns_match():
    """Portfel, który zarabia dokładnie tyle co indeks, musi dać na wykresie tę samą linię - inaczej porównanie jest krzywe."""
    from core.performance import same_flows
    pf = ctx_of([op("AAPL.US", 50, D0)], [cash("DEPOSIT", "2026-02-10", 30000), cash("WITHDRAWAL", "2026-06-10", -10000)]).pf
    assert same_flows(pf.returns, pf.flows).to_numpy() == pytest.approx(pf.equity.to_numpy(), rel=1e-9)
