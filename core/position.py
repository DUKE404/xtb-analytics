"""Jedna pozycja: transakcje kupna i sprzedaży odtworzone z tabel otwartych i zamkniętych pozycji."""
from __future__ import annotations

import pandas as pd

COLS = ["time", "side", "qty", "price", "account", "result"]


def trades(open_: pd.DataFrame, closed: pd.DataFrame, symbol: str) -> pd.DataFrame:
    """Transakcje instrumentu od najstarszej. XTB dzieli jedno zlecenie na kilka wierszy (FIFO), więc wiersze z tym samym
    czasem, stroną i ceną sumują się w jedną transakcję. `result`: wynik zamknięcia z raportu (tylko przy zamknięciu)."""
    other = {"BUY": "SELL", "SELL": "BUY"}
    rows = []
    for df, is_closed in ((open_, False), (closed, True)):
        for r in df[df["symbol"] == symbol].to_dict("records") if len(df) else []:
            side, acc = str(r.get("type") or "BUY"), str(r.get("account") or "")
            rows.append((r["open_time"], side, float(r["volume"]), float(r["open_price"]), acc, None))
            if is_closed and not pd.isna(r["close_time"]):
                rows.append((r["close_time"], other.get(side, "SELL"), float(r["volume"]), float(r["close_price"]), acc,
                             float(r.get("gross_pl") or 0.0)))
    t = pd.DataFrame(rows, columns=COLS)
    if not len(t):
        return t
    t["time"] = pd.to_datetime(t["time"])
    t["closing"] = t["result"].notna()
    t["result"] = t["result"].astype(float)
    g = t.groupby(["time", "side", "price", "account", "closing"], as_index=False).agg(
        qty=("qty", "sum"), result=("result", lambda s: s.sum(min_count=1)))
    return g.sort_values("time").reset_index(drop=True)[COLS]
