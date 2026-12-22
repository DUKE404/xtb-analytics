"""Kontekst analizy: sparsowany eksport + mapowanie + dane rynkowe + odtworzony portfel.

Jeden kontekst = jedna sesja użytkownika. Trzymany wyłącznie w pamięci procesu.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import pandas as pd

from core.portfolio import Portfolio
from data.loader import (BASE_CHOICES, BENCHMARK_KEYS, MarketBundle, build_portfolio, cfd_symbols, convert_export,
                         export_between, load_market, resolve_since, resolve_until, valuation_date,
                         without_cfd)
from data.manual import is_manual, manual_accounts
from data.manual import price_warnings as manual_price_warnings
from data.manual import validate as validate_manual
from data.mapping import build_mapping
from data.sample_generator import ensure_sample
from data.xtb_parser import XTBExport, merge_exports, parse_accounts

DEFAULT_RF = 0.04
DEFAULT_BENCH = "MSCIW"
BENCH_CHOICES = ["SP500", "NDX", "MSCIW"]


def make_provider(is_demo: bool):
    if is_demo:
        from data.synthetic import SyntheticMarketData
        return SyntheticMarketData()
    from data.providers import LiveMarketData
    return LiveMarketData()


@dataclass
class Ctx:
    export: XTBExport             # kwoty przeliczone na walutę wyświetlania (bazową)
    mapping: pd.DataFrame
    market: MarketBundle
    pf: Portfolio
    provider: object
    is_demo: bool
    files: list = field(default_factory=list, repr=False)
    export_raw: XTBExport | None = None       # scalone rachunki, kwoty w walutach rachunków (jak w plikach)
    export_pln: XTBExport | None = None       # to samo w złotych - do podatków
    parsed: list = field(default_factory=list, repr=False)   # wszystkie wgrane rachunki, także odznaczone
    overrides: pd.DataFrame | None = None
    pf_full: Portfolio | None = None          # cała historia (pf może być przycięty do okna analizy)
    exclude_cfd: bool = False
    has_cfd: bool = False
    since: str = ""                           # kod okna analizy ("", "ytd", "12m", ... albo data)
    since_date: pd.Timestamp | None = None
    until: str = ""                           # koniec okna analizy (data) albo "" = do daty raportu
    until_date: pd.Timestamp | None = None
    report_date: pd.Timestamp | None = None   # data raportu XTB (skład portfela); pf_full.as_of to dzień wyceny
    manual: list = field(default_factory=list)   # pozycje dodane ręcznie (po walidacji)
    _cache: dict = field(default_factory=dict, repr=False)

    @property
    def meta_full(self) -> pd.DataFrame:
        """Mapowanie wszystkich instrumentów z eksportu (także wyłączonych CFD) - potrzebne podatkom."""
        return self.mapping.set_index("symbol")

    @property
    def base(self) -> str:
        return self.market.base

    @property
    def accounts(self) -> list[dict]:
        return list(self.export_raw.accounts) if self.export_raw is not None else []

    @property
    def account_currencies(self) -> tuple:
        cur = {a["currency"] for a in self.accounts if a.get("selected")}
        return tuple(sorted(cur)) or ("PLN",)

    def cash_by_currency(self) -> dict:
        """Dzisiejsza gotówka per waluta rachunku, wyrażona w walucie bazowej."""
        cc = self.pf.cash_by_currency
        if cc is None or not len(cc):
            return {self.base: float(self.pf.cash.iloc[-1])}
        return {str(k): float(v) for k, v in cc.iloc[-1].items()}

    def memo(self, key, fn):
        """Wynik drogiego obliczenia liczony raz na sesję."""
        if key not in self._cache:
            self._cache[key] = fn()
        return self._cache[key]

    def bench_returns(self) -> pd.DataFrame:
        """Dzienne zwroty benchmarków w walucie bazowej na kalendarzu portfela."""
        def build():
            from core.performance import levels_to_returns
            cols = [k for k in BENCHMARK_KEYS if k in self.market.benchmarks_base.columns]
            return levels_to_returns(self.market.benchmarks_base[cols], self.pf.dates)
        return self.memo("bench_returns", build)

    def bench_label(self, key: str) -> str:
        from data.providers import benchmark_label
        return benchmark_label(key, self.base, self.market.benchmark_currency.get(key))

    def bench_series(self, key: str) -> pd.Series:
        br = self.bench_returns()
        if key in br.columns:
            return br[key]
        return br.iloc[:, 0] if br.shape[1] else pd.Series(dtype=float)

    def bench_full(self, key: str) -> pd.Series:
        """Dzienne zwroty benchmarku na kalendarzu całej historii portfela (niezależnie od okresu analizy)."""
        from core.performance import levels_to_returns
        pf = self.pf_full or self.pf
        if key not in self.market.benchmarks_base.columns:
            return pd.Series(dtype=float)
        return self.memo(("bench_full", key), lambda: levels_to_returns(self.market.benchmarks_base[[key]], pf.dates)[key])

    def export_full(self) -> XTBExport:
        """Eksport z całej historii w walucie wyświetlania (`export` bywa przycięty do okresu analizy)."""
        return self.memo("export_full", lambda: convert_export(self.export_raw, self.market.fx, self.market.base))

    def dividends(self) -> pd.DataFrame:
        """Wypłaty dywidend z całej historii (core/dividends.py); w widoku bez CFD bez wyrównań dywidend od CFD."""
        def build():
            from core.dividends import payments
            pay = payments(self.export_full().cash)
            return pay[~pay["symbol"].isin(cfd_symbols(self.mapping))].reset_index(drop=True) if self.exclude_cfd else pay
        return self.memo("dividends", build)

    def risk_inputs_full(self) -> tuple:
        """To samo co `risk_inputs`, ale „na dziś”, bez względu na okres analizy (Przegląd, karta pozycji)."""
        def build():
            from core.risk import risk_inputs
            pf = self.pf_full or self.pf
            return risk_inputs(pf.current_exposure(), self.market.asset_returns(pf.meta).loc[:pf.as_of])
        return self.memo("risk_inputs_full", build)

    def asset_returns(self) -> pd.DataFrame:
        return self.memo("asset_returns", lambda: self.market.asset_returns(self.pf.meta).loc[:self.pf.as_of])

    def risk_inputs(self, lookback: int = 504):
        """(zwroty instrumentów w walucie bazowej, bieżące ekspozycje, uwagi) - wejście do miar ryzyka."""
        def build():
            from core.risk import risk_inputs
            return risk_inputs(self.pf.current_exposure(), self.asset_returns(), lookback)
        return self.memo(("risk_inputs", lookback), build)


def build_context(files: list[tuple[str, bytes]] | None, overrides: pd.DataFrame | None = None,
                  provider=None, base: str = "PLN", accounts: list[str] | None = None, parsed: list | None = None,
                  exclude: list[str] | None = None, exclude_cfd: bool = False, since: str = "",
                  until: str = "", today=None, manual: list | None = None) -> Ctx:
    """files=None -> dane przykładowe (tryb demo, notowania syntetyczne, bez sieci).

    base        - waluta wyświetlania (PLN / USD / EUR),
    accounts    - numery rachunków do wliczenia (None albo nic pasującego = wszystkie wgrane),
    exclude     - numery rachunków do pominięcia (gdy nie podano `accounts`); nowo wgrany rachunek jest wliczany,
    parsed      - już sparsowane rachunki (zmiana widoku nie wymaga ponownego czytania plików),
    exclude_cfd - portfel bez CFD: ich wynik jest traktowany jak wpłata / wypłata,
    since       - od kiedy analizować ("", "ytd", "12m", "24m", "36m" albo data RRRR-MM-DD),
    until       - do kiedy analizować (data RRRR-MM-DD; "" = do dnia wyceny),
    today       - dzień wyceny. Domyślnie: dla prawdziwych notowań dzisiejsza data (portfel z raportu jest
                  przedłużany bieżącymi cenami), dla danych przykładowych i syntetycznych - data raportu.
    manual      - pozycje dodane ręcznie (data/manual.py); każda waluta to wirtualny rachunek „Ręczne XXX”.
                  W trybie demo pomijane.
    """
    is_demo = files is None
    if is_demo:
        with open(ensure_sample(), "rb") as fh:
            files = [("xtb_sample_export.xlsx", fh.read())]
    if parsed is None:
        parsed = parse_accounts(files)
    manual = [] if is_demo else validate_manual(manual)
    parsed = [e for e in parsed if not is_manual(e.account)] + manual_accounts(manual)
    ids = {e.account for e in parsed}
    chosen = [a for a in (accounts or []) if a in ids] or None
    if chosen is None and exclude:
        chosen = [e.account for e in parsed if e.account not in set(exclude)] or None
    raw = merge_exports(parsed, chosen)
    base = base if base in BASE_CHOICES else "PLN"
    mapping = build_mapping(raw.symbols, overrides, hints=raw.instruments)
    provider = provider or make_provider(is_demo)
    if today is None and not is_demo and not getattr(provider, "is_synthetic", False):
        today = pd.Timestamp.today()
    if raw.as_of is not None:
        val = valuation_date(raw.as_of, today)
    else:                                              # same pozycje ręczne nie mają daty raportu: wycena idzie do dziś
        val = valuation_date(today, today) if today is not None else None
    market = load_market(raw, mapping, provider, as_of=val, base=base)
    has_cfd = bool(cfd_symbols(mapping) & set(raw.symbols))
    exclude_cfd = bool(exclude_cfd and has_cfd)
    work = without_cfd(raw, mapping) if exclude_cfd else raw
    pf_full = build_portfolio(work, mapping, market, as_of=val)
    pf_full.warnings.extend(manual_price_warnings(manual, market.prices))
    report = pd.Timestamp(raw.as_of).normalize() if raw.as_of is not None else pf_full.as_of
    gap = int((pf_full.as_of - report).days)
    if gap > 0:
        pf_full.warnings.append(
            f"Wycena na {pf_full.as_of:%d.%m.%Y} przy składzie i gotówce z raportu XTB z {report:%d.%m.%Y}: po tej dacie liczą "
            "się tylko zmiany cen i kursów. Transakcji, wpłat i dywidend z ostatnich "
            f"{gap} dni tu nie ma - wgraj nowy eksport, żeby je uwzględnić."
            + (" Raport ma ponad dwa tygodnie, więc różnica może być duża." if gap > 14 else ""))
    end = resolve_until(until, pf_full.as_of, pf_full.dates[0])
    start = resolve_since(since, end if end is not None else pf_full.as_of, pf_full.dates[0])
    pf = pf_full.window(start, end) if (start is not None or end is not None) else pf_full
    export = convert_export(work, market.fx, market.base)
    if start is not None or end is not None:
        export = export_between(export, start, end)
    export_pln = convert_export(raw, market.fx_pln, "PLN")          # podatki: zawsze wszystko, zawsze w złotych
    return Ctx(export=export, mapping=mapping, market=market, pf=pf, provider=provider, is_demo=is_demo,
               files=files, export_raw=raw, export_pln=export_pln, parsed=parsed, overrides=overrides,
               pf_full=pf_full, exclude_cfd=exclude_cfd, has_cfd=has_cfd,
               since=str(since or "") if start is not None else "", since_date=start,
               until=end.strftime("%Y-%m-%d") if end is not None else "", until_date=end, report_date=report,
               manual=manual)
