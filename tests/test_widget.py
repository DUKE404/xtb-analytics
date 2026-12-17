"""Widżet na ekranie głównym: tekst składu portfela i publiczne notowania."""
from __future__ import annotations

import re

import pandas as pd

from data.providers import parse_download
from server.widget import LIMIT, _short
from tests.helpers import authed_client

TOKEN = re.compile(r"^([A-Za-z0-9.^=-]{1,24})\*(-?[\d.]+(?:e-?\d+)?)(?:\*([A-Z]{3}))?@([\d.]+(?:e-?\d+)?)$")   # jak w widget.js


def _demo(client):
    r = client.post("/api/session", data={"demo": "1"})
    assert r.status_code == 201, r.get_data(as_text=True)
    return r.get_json()["sid"]


def parse(text: str) -> dict:
    """Ten sam odczyt co parse() w widget.js."""
    words = text.split()
    snap = {"base": "PLN", "k": None, "d": None, "fx": {}, "pos": []}
    for w in words[words.index("XTBA1") + 1:]:
        if re.fullmatch(r"[A-Z]{3}", w):
            snap["base"] = w
        elif w.startswith("K="):
            snap["k"] = float(w[2:])
        elif w.startswith("D="):
            snap["d"] = float(w[2:])
        elif w.startswith("FX="):
            snap["fx"] = {c: float(r) for c, r in (p.split(":") for p in w[3:].split(","))}
        elif w.startswith("T="):
            continue
        else:
            m = TOKEN.match(w)
            assert m, f"nieczytelna pozycja: {w}"
            snap["pos"].append({"t": m[1], "m": float(m[2]), "c": m[3], "p0": float(m[4])})
    return snap


def test_widget_text_reproduces_portfolio_value():
    c = authed_client()
    sid = _demo(c)
    w = c.get(f"/api/session/{sid}/widget").get_json()
    assert len(w["text"]) <= LIMIT and w["text"].startswith("XTBA1 PLN ")
    snap = parse(w["text"])
    assert snap["pos"] and snap["d"] is not None
    # wartość z tekstu w dniu składu (ceny p0, kursy FX) = wartość portfela w aplikacji
    value = snap["k"] + sum(p["m"] * p["p0"] * (snap["fx"][p["c"]] if p["c"] else 1.0) for p in snap["pos"])
    assert abs(value - w["value"]) < 0.002 * w["value"] + 2
    assert w["positions"] == len(snap["pos"])
    # nic poza tickerami, liczbami i datą: każde słowo ma jeden ze znanych kształtów
    for word in w["text"].split():
        assert word in ("XTBA1", "PLN") or re.match(r"^(T=\d{4}-\d{2}-\d{2}|K=-?\d+|D=-?\d+|FX=[A-Z:.,\d]+)$", word) or TOKEN.match(word), word


def test_widget_text_folds_smallest_positions_when_too_long(monkeypatch):
    import server.widget as W
    monkeypatch.setattr(W, "LIMIT", 120)
    c = authed_client()
    sid = _demo(c)
    w = c.get(f"/api/session/{sid}/widget").get_json()
    assert len(w["text"]) <= 120 and w["frozen"] > 0
    snap = parse(w["text"])
    value = snap["k"] + sum(p["m"] * p["p0"] * (snap["fx"][p["c"]] if p["c"] else 1.0) for p in snap["pos"])
    assert abs(value - w["value"]) < 0.002 * w["value"] + 2     # pominięte pozycje są w części stałej K


def test_widget_text_needs_login():
    c = authed_client()
    sid = _demo(c)
    anon = c.application.test_client()
    assert anon.get(f"/api/session/{sid}/widget").status_code == 401


def test_quotes_endpoint_is_public_and_validated():
    c = authed_client()
    anon = c.application.test_client()
    r = anon.get("/api/quotes?t=AAPL,CDR.WA,%5EGSPC,USDPLN%3DX")
    assert r.status_code == 200
    q = r.get_json()["q"]
    assert set(q) == {"AAPL", "CDR.WA", "^GSPC", "USDPLN=X"}
    assert all(len(v) == 2 and v[0] > 0 and v[1] > 0 for v in q.values())
    assert r.headers["Cache-Control"] == "no-store"
    assert anon.get("/api/quotes").status_code == 400
    assert anon.get("/api/quotes?t=a%20b").status_code == 400
    assert anon.get("/api/quotes?t=" + ",".join(f"T{i}" for i in range(61))).status_code == 400


def test_quotes_rate_limited_per_ip():
    import server.app as A
    c = authed_client()
    anon = c.application.test_client()
    codes = [anon.get("/api/quotes?t=AAPL", environ_base={"REMOTE_ADDR": "10.0.0.9"}).status_code
             for _ in range(A.QUOTES_PER_IP + 1)]
    assert codes[-1] == 429 and set(codes[:-1]) == {200}
    assert anon.get("/api/quotes?t=AAPL", environ_base={"REMOTE_ADDR": "10.0.0.10"}).status_code == 200


def test_parse_download_takes_last_and_previous_close():
    idx = pd.to_datetime(["2026-12-14", "2026-12-15", "2026-12-16", "2026-12-17"])
    cols = pd.MultiIndex.from_product([["Close", "Open"], ["AAPL", "CDR.WA"]])
    df = pd.DataFrame([[248.0, 255.0, 1, 1], [249.5, 258.0, 1, 1], [250.1, None, 1, 1], [252.4, 257.8, 1, 1]], index=idx, columns=cols)
    out = parse_download(df, ["AAPL", "CDR.WA", "XXX"])
    assert out == {"AAPL": [252.4, 250.1], "CDR.WA": [257.8, 258.0]}
    assert parse_download(pd.DataFrame(), ["AAPL"]) == {}


def test_short_number_has_no_exponent():
    assert _short(1234567.891) == "1234568"      # liczby całkowite zostają całe
    assert _short(0.000123456789) == "0.000123457"
    assert _short(-4.0) == "-4"
    assert "e" not in _short(9.87654321e-7)
