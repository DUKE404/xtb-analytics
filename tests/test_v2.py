"""Wersja 2.0: poprawność liczb, karta pozycji, dywidendy, kod odzyskiwania, sesje i komunikaty błędów."""
import io

import numpy as np
import pandas as pd
import pytest

from core import dividends as D
from core.position import trades
from data.cache import Cache
from data.sample_generator import ensure_sample
from data.synthetic import SyntheticMarketData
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


def test_recovery_does_not_reveal_accounts_and_locks_after_failures(account):
    acc, uid = account
    fake = acc.recovery_params("ola")["salt"]
    assert fake == acc.recovery_params("ola")["salt"] and len(fake) == 32 and acc.recovery_params("nikt")["salt"] != fake
    acc.set_recovery(uid, TEST_KEY, **REC)
    codes = set()
    for _ in range(12):
        with pytest.raises(AuthError) as e:
            acc.recovery_open("ola", "00" * 32, ip="1.2.3.4")
        codes.add(e.value.status)
    assert 429 in codes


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
