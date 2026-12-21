"""Pozycje dodane ręcznie (data/manual.py): walidacja, wirtualne rachunki, przeliczenie portfela przez API."""
import io
import json

import pandas as pd
import pytest

from data import manual as M
from data.xtb_parser import XTBFormatError
from tests.helpers import authed_client
from tests.test_server import strict_json, synthetic_provider

ROW = {"id": "a1", "exchange": "US", "ticker": "aapl", "qty": "2,5", "price": "200", "date": "2025-06-02", "kind": "stock"}


def test_validate_normalizes_rows():
    out = M.validate([ROW, {**ROW, "id": "a2", "ticker": "CDR.PL", "exchange": "PL", "kind": "ETF", "name": "  CD   Projekt "}],
                     today="2026-12-21")
    assert out[0] == {"id": "a1", "exchange": "US", "ticker": "AAPL", "symbol": "AAPL.US", "name": "", "kind": "STOCK",
                      "qty": 2.5, "price": 200.0, "date": "2025-06-02", "currency": "USD"}
    assert out[1]["symbol"] == "CDR.PL" and out[1]["currency"] == "PLN" and out[1]["name"] == "CD Projekt"
    assert out[1]["kind"] == "ETF"
    assert M.validate(None) == []


@pytest.mark.parametrize("patch,msg", [
    ({"exchange": "XX"}, "giełdę"), ({"ticker": "A B"}, "symbol"), ({"qty": "0"}, "większą od zera"),
    ({"price": "abc"}, "nie jest liczba"), ({"date": "2027-01-01"}, "data zakupu"), ({"date": ""}, "datę"),
])
def test_validate_rejects_bad_rows(patch, msg):
    with pytest.raises(XTBFormatError, match=msg):
        M.validate([{**ROW, **patch}], today="2026-12-21")
    with pytest.raises(XTBFormatError):
        M.validate([ROW] * (M.MAX_POSITIONS + 1))


def test_manual_accounts_build_export_per_currency():
    rows = M.validate([ROW, {**ROW, "id": "b", "exchange": "PL", "ticker": "CDR", "qty": "10", "price": "250,5"}], today="2026-12-21")
    accs = {e.account: e for e in M.manual_accounts(rows)}
    assert set(accs) == {"Ręczne USD", "Ręczne PLN"} and all(M.is_manual(a) for a in accs)
    usd = accs["Ręczne USD"]
    assert usd.currency == "USD" and usd.as_of is None and usd.instruments["AAPL.US"]["category"] == "STOCK"
    op = usd.open.iloc[0]
    assert op["symbol"] == "AAPL.US" and op["volume"] == 2.5 and op["open_price"] == 200.0 and op["type"] == "BUY"
    kinds = usd.cash.sort_values("time")[["kind", "amount"]].values.tolist()
    assert kinds == [["DEPOSIT", 500.0], ["STOCK_PURCHASE", -500.0]]       # dopłata = koszt, gotówka bez zmian
    assert accs["Ręczne PLN"].cash["amount"].sum() == 0


@pytest.fixture(scope="module")
def client():
    return authed_client(synthetic_provider)


def _session(client, sample_path, manual=None):
    form = {"files": (io.BytesIO(open(sample_path, "rb").read()), "eksport.xlsx")}
    if manual is not None:
        form["manual"] = json.dumps(manual)
    r = client.post("/api/session", data=form, content_type="multipart/form-data")
    assert r.status_code == 201, r.get_data(as_text=True)[:400]
    return strict_json(r)


def _ctx(client, sid):
    return client.application.extensions["sessions"]._data[sid][0]


def test_manual_position_adds_value_and_deposit(client, sample_path):
    base = _session(client, sample_path)
    pln = {"id": "p1", "exchange": "PL", "ticker": "CDR", "qty": "10", "price": "250,5", "date": "2025-09-01"}
    out = _session(client, sample_path, [pln])
    assert {a["id"] for a in out["accounts"] if a["selected"]} == {"Ręczne PLN", "rachunek"}
    a, b = _ctx(client, base["sid"]).pf_full, _ctx(client, out["sid"]).pf_full
    assert b.flows.sum() - a.flows.sum() == pytest.approx(2505.0)           # wpłaty netto + koszt zakupu
    assert b.cash.iloc[-1] == pytest.approx(a.cash.iloc[-1])                # gotówka bez zmian
    value = 10 * float(b.prices["CDR.PL"].iloc[-1])                       # 10 sztuk dodanych ręcznie po bieżącej cenie
    assert b.equity.iloc[-1] - a.equity.iloc[-1] == pytest.approx(value, rel=1e-6) and value > 0
    assert b.qty["CDR.PL"].iloc[-1] - a.qty["CDR.PL"].iloc[-1] == pytest.approx(10)   # dokłada się do pozycji z XTB
    assert out["manual"][0]["symbol"] == "CDR.PL"
    lst = strict_json(client.get(f"/api/session/{out['sid']}/screen/companies-list"))
    rows = next(blk for blk in lst["blocks"] if blk["kind"] == "table" and blk["title"] == "Twoje pozycje")["rows"]
    assert sum(r["name"] == "CD Projekt" for r in rows) == 1                # sztuki z XTB i ręczne w jednym wierszu
    warn = " ".join(_ctx(client, out["sid"]).pf_full.warnings)
    assert "odbiega od notowań z dnia zakupu" in warn and "CDR" in warn         # 250,50 zł przy notowaniach demo ~50 zł


def test_manual_put_edit_remove_and_survives_view_and_mapping_changes(client, sample_path):
    out = _session(client, sample_path)
    sid = out["sid"]
    equity0 = out["equity"]
    r = client.put(f"/api/session/{sid}/manual", json={"positions": [ROW]})
    assert r.status_code == 200 and r.get_json()["manual"][0]["symbol"] == "AAPL.US"
    assert r.get_json()["equity"] > equity0
    # zmiana widoku i tickerów nie gubi pozycji
    assert client.put(f"/api/session/{sid}/view", json={"base": "USD"}).get_json()["manual"]
    m = client.put(f"/api/session/{sid}/mapping", json={"mapping": [{"symbol": "PKN.PL", "sector": "Paliwa"}]}).get_json()
    assert m["manual"] and "Ręczne USD" in [a["id"] for a in m["accounts"]]
    # odznaczony rachunek ręczny zostaje odznaczony po edycji pozycji
    sel = [a["id"] for a in m["accounts"] if a["id"] != "Ręczne USD"]
    client.put(f"/api/session/{sid}/view", json={"accounts": sel})
    again = client.put(f"/api/session/{sid}/manual", json={"positions": [{**ROW, "qty": "3"}]}).get_json()
    assert next(a for a in again["accounts"] if a["id"] == "Ręczne USD")["selected"] is False
    # błąd danych: czytelny komunikat, sesja bez zmian
    bad = client.put(f"/api/session/{sid}/manual", json={"positions": [{**ROW, "qty": "-1"}]})
    assert bad.status_code == 422 and "większą od zera" in bad.get_json()["error"]
    # usunięcie wszystkich: rachunek ręczny znika
    gone = client.put(f"/api/session/{sid}/manual", json={"positions": []}).get_json()
    assert gone["manual"] == [] and not any(M.is_manual(a["id"]) for a in gone["accounts"])


def test_manual_ignored_in_demo_and_exchanges_in_health(client):
    sid = strict_json(client.post("/api/session", data={"demo": "1", "manual": json.dumps([ROW])}))["sid"]
    assert not any(M.is_manual(a["id"]) for a in client.get(f"/api/session/{sid}").get_json()["accounts"])
    r = client.put(f"/api/session/{sid}/manual", json={"positions": [ROW]})
    assert r.status_code == 400 and r.get_json()["code"] == "demo"
    ex = client.get("/api/health").get_json()["settings"]["exchanges"]
    assert {"value": "US", "label": "USA (NYSE, Nasdaq)", "currency": "USD"} in ex and any(e["value"] == "PL" for e in ex)


def test_manual_bought_on_report_date_is_counted(client, sample_path):
    """Pozycja z dnia raportu wchodzi do portfela (na prawdziwych notowaniach wycena idzie do dziś, więc liczą się
    też zakupy po dacie eksportu; dane syntetyczne w testach kończą się w dniu raportu)."""
    out = _session(client, sample_path)
    day = pd.Timestamp(out["report_date"]).strftime("%Y-%m-%d")
    before = _ctx(client, out["sid"]).pf_full.qty["AAPL.US"].iloc[-1]
    client.put(f"/api/session/{out['sid']}/manual", json={"positions": [{**ROW, "date": day}]})
    after = _ctx(client, out["sid"]).pf_full.qty["AAPL.US"].iloc[-1]
    assert after - before == pytest.approx(2.5)
