"""Pozycje dodane ręcznie (akcje i ETF-y spoza eksportu XTB).

Użytkownik podaje: giełdę, symbol, liczbę sztuk, cenę zakupu i datę. Każda waluta dostaje własny, wirtualny
rachunek („Ręczne USD”), zbudowany tak jak sparsowany eksport xStation: otwarta pozycja kupna oraz dwie operacje
gotówkowe z dnia zakupu - wpłata równa kosztowi i zakup akcji. Pieniądze przychodzą więc „spoza portfela”
(jak dopłata), gotówka się nie zmienia, a dalej wszystko - wycena, wyniki, ryzyko, widżet - liczy się tak samo
jak dla pozycji z XTB. Kwoty są w walucie giełdy, bo rachunek ma walutę instrumentu.

Pozycje leżą w zaszyfrowanym sejfie użytkownika (ustawienie `manual`) i trafiają na serwer razem z plikami
eksportu na czas sesji - jak poprawki tickerów.
"""
from __future__ import annotations

import re

import pandas as pd

from core.portfolio import MANUAL_COMMENT
from data.mapping import SUFFIX_RULES
from data.xtb_parser import CASH_OUT, OPEN_OUT, XTBExport, XTBFormatError, _empty

ACCOUNT_PREFIX = "Ręczne"
MAX_POSITIONS = 100
EXCHANGES = {  # sufiks symbolu XTB -> nazwa giełdy w formularzu
    "US": "USA (NYSE, Nasdaq)", "PL": "GPW (Warszawa)", "DE": "Niemcy (Xetra)", "UK": "Wielka Brytania (Londyn)",
    "FR": "Francja (Paryż)", "NL": "Holandia (Amsterdam)", "IT": "Włochy (Mediolan)", "ES": "Hiszpania (Madryt)",
    "CH": "Szwajcaria", "SE": "Szwecja", "DK": "Dania", "NO": "Norwegia", "BE": "Belgia", "PT": "Portugalia",
    "FI": "Finlandia", "CZ": "Czechy (Praga)",
}
_TICKER = re.compile(r"^[A-Z0-9][A-Z0-9\-]{0,11}$")


def exchanges() -> list[dict]:
    """Lista giełd do formularza: sufiks, nazwa, waluta notowań."""
    return [{"value": k, "label": v, "currency": SUFFIX_RULES[k][2]} for k, v in EXCHANGES.items()]


def is_manual(account: str) -> bool:
    return str(account or "").startswith(ACCOUNT_PREFIX + " ")


def _num(v, what: str) -> float:
    try:
        x = float(str(v).replace(",", ".").replace("\u00a0", "").replace(" ", ""))
    except (TypeError, ValueError):
        raise XTBFormatError(f"{what}: to nie jest liczba.") from None
    if not (x > 0) or x != x or x == float("inf"):
        raise XTBFormatError(f"{what}: podaj liczbę większą od zera.")
    return x


def validate(rows, today=None) -> list[dict]:
    """Sprawdza i porządkuje pozycje z telefonu. Błąd = XTBFormatError z komunikatem dla użytkownika."""
    if rows is None:
        return []
    if not isinstance(rows, list):
        raise XTBFormatError("Pozycje dodane ręcznie: zły format danych.")
    if len(rows) > MAX_POSITIONS:
        raise XTBFormatError(f"Można dodać najwyżej {MAX_POSITIONS} pozycji ręcznie.")
    today = pd.Timestamp(today or pd.Timestamp.today()).normalize()
    out = []
    for i, r in enumerate(rows, 1):
        if not isinstance(r, dict):
            raise XTBFormatError(f"Pozycja {i}: zły format danych.")
        ex = str(r.get("exchange") or "").upper()
        if ex not in EXCHANGES:
            raise XTBFormatError(f"Pozycja {i}: wybierz giełdę z listy.")
        ticker = str(r.get("ticker") or "").strip().upper()
        ticker = re.sub(r"\.(%s)$" % "|".join(EXCHANGES), "", ticker)          # „AAPL.US” = „AAPL” na giełdzie US
        if not _TICKER.match(ticker):
            raise XTBFormatError(f"Pozycja {i}: symbol to litery i cyfry, np. AAPL albo CDR.")
        label = f"Pozycja {i} ({ticker})"
        qty = _num(r.get("qty"), f"{label}: liczba sztuk")
        price = _num(r.get("price"), f"{label}: cena zakupu")
        try:
            day = pd.Timestamp(str(r.get("date") or "")).normalize()
        except (TypeError, ValueError, AttributeError):        # pusty tekst daje NaT bez metody normalize
            day = pd.NaT
        if pd.isna(day):
            raise XTBFormatError(f"{label}: podaj datę zakupu.")
        if day > today or day < pd.Timestamp("1990-01-01"):
            raise XTBFormatError(f"{label}: data zakupu musi być między 1990 rokiem a dziś.")
        kind = "ETF" if str(r.get("kind") or "").upper() == "ETF" else "STOCK"
        name = re.sub(r"\s+", " ", str(r.get("name") or "")).strip()[:60]
        rid = re.sub(r"[^A-Za-z0-9_-]", "", str(r.get("id") or ""))[:32] or f"m{i}"
        out.append({"id": rid, "exchange": ex, "ticker": ticker, "symbol": f"{ticker}.{ex}", "name": name,
                    "kind": kind, "qty": qty, "price": price, "date": f"{day:%Y-%m-%d}",
                    "currency": SUFFIX_RULES[ex][2]})
    return out


def manual_accounts(rows: list[dict]) -> list[XTBExport]:
    """Wirtualne rachunki (po jednym na walutę) w formacie sparsowanego eksportu XTB."""
    by_cur: dict[str, list[dict]] = {}
    for r in rows or []:
        by_cur.setdefault(r["currency"], []).append(r)
    out = []
    for cur, items in sorted(by_cur.items()):
        opens, cash, info = [], [], {}
        for k, r in enumerate(items):
            # zakup w środku dnia: wpłata chwilę przed zakupem, oba wpisy tego samego dnia co pozycja
            t = pd.Timestamp(r["date"]) + pd.Timedelta(hours=12)
            cost = round(r["qty"] * r["price"], 2)
            pos_id = f"R{r['id']}"
            opens.append({"position": pos_id, "symbol": r["symbol"], "type": "BUY", "volume": r["qty"], "open_time": t,
                          "open_price": r["price"], "market_price": float("nan"), "purchase_value": cost, "margin": cost,
                          "commission": 0.0, "swap": 0.0, "rollover": 0.0, "gross_pl": 0.0,
                          "comment": MANUAL_COMMENT})
            cash.append({"id": f"{pos_id}-w", "type_raw": "Wpłata (pozycja dodana ręcznie)", "kind": "DEPOSIT",
                         "time": t - pd.Timedelta(seconds=1), "comment": f"Pozycja dodana ręcznie: {r['symbol']}",
                         "symbol": "", "amount": cost})
            cash.append({"id": f"{pos_id}-z", "type_raw": "Stock purchase", "kind": "STOCK_PURCHASE", "time": t,
                         "comment": f"OPEN BUY {r['qty']:g} @ {r['price']:g}", "symbol": r["symbol"], "amount": -cost})
            hint = {"category": r["kind"], "currency": cur}
            if r["name"]:
                hint["name"] = r["name"]
            info[r["symbol"]] = hint
        op = pd.DataFrame(opens, columns=OPEN_OUT) if opens else _empty(OPEN_OUT)
        ca = pd.DataFrame(cash, columns=CASH_OUT).sort_values("time").reset_index(drop=True) if cash else _empty(CASH_OUT)
        for c in ("volume", "open_price", "market_price", "purchase_value", "margin", "commission", "swap", "rollover", "gross_pl"):
            op[c] = op[c].astype(float)
        ca["amount"] = ca["amount"].astype(float)
        # bez własnej daty raportu: skład z XTB nadal jest „z dnia eksportu”, a wycena i tak idzie do dziś
        exp = XTBExport(open=op, cash=ca, as_of=None, currency=cur,
                        instruments=info, original_currency=cur, account=f"{ACCOUNT_PREFIX} {cur}", files=[])
        exp.notes.append(f"{len(items)} {'pozycja dodana' if len(items) == 1 else 'pozycje dodane'} ręcznie w {cur}.")
        out.append(exp)
    return out


def price_warnings(rows: list[dict], prices: pd.DataFrame, tolerance: float = 0.25) -> list[str]:
    """Ręczna cena zakupu daleko od notowań z dnia zakupu: zwykle literówka albo inna waluta (pensy / funty)."""
    bad = []
    for r in rows or []:
        sym = r["symbol"]
        if sym not in prices.columns:
            continue
        s = prices[sym].dropna().loc[:pd.Timestamp(r["date"])]
        if not len(s) or s.iloc[-1] <= 0:
            continue
        ratio = r["price"] / float(s.iloc[-1])
        if abs(ratio - 1) > tolerance:
            pl = lambda x: f"{float(x):.2f}".replace(".", ",")          # noqa: E731
            bad.append(f"{r['ticker']} (wpisano {pl(r['price'])}, notowania {pl(s.iloc[-1])} {r['currency']})")
    if not bad:
        return []
    return ["Cena zakupu pozycji dodanej ręcznie mocno odbiega od notowań z dnia zakupu: " + "; ".join(bad[:6])
            + ". Wartość liczę z notowań, ale wpłata i wynik od zakupu biorą wpisaną cenę - sprawdź cenę, walutę i datę."]

