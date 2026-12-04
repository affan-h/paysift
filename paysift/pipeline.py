"""End-to-end analysis: raw file -> standard data -> quality -> tests -> ranking."""

from __future__ import annotations

import time
from dataclasses import dataclass, field

import pandas as pd

from paysift.benford import benford_table, conformity, top_digit_spikes
from paysift.checks import (
    benford_vendor_exceptions,
    ensure_types,
    name_variant_exceptions,
    prepare_pay,
    run_row_tests,
)
from paysift.config import AnalysisConfig
from paysift.mapping import standardize
from paysift.quality import CoverageWindow, dq_frame, find_coverage_window, monthly_counts, run_quality_checks
from paysift.scoring import score_vendors
from paysift.vendors import add_vendor_keys, find_name_variants


@dataclass
class AnalysisResult:
    config: AnalysisConfig
    mapping: dict[str, str]
    payments: pd.DataFrame          # analysed rows, standard columns
    data_quality: pd.DataFrame
    coverage: CoverageWindow | None
    window_applied: bool
    rows_in_file: int
    rows_excluded: int
    exceptions: pd.DataFrame
    vendor_ranking: pd.DataFrame
    score_breakdown: pd.DataFrame
    name_variants: pd.DataFrame
    benford_digits: pd.DataFrame
    benford_mad: float
    benford_conformity: str
    benford_n: int
    benford_spikes: pd.DataFrame
    vendor_benford: pd.DataFrame
    monthly_rows: pd.DataFrame = field(default_factory=pd.DataFrame)  # whole file, for the coverage chart
    timings: dict[str, float] = field(default_factory=dict)

    @property
    def summary(self) -> dict:
        p, e = self.payments, self.exceptions
        flagged_rows = e.dropna(subset=["row_id"])["row_id"].nunique()
        flagged_amt = p.loc[p["row_id"].isin(e["row_id"].dropna()), "amount"].abs().sum()
        return {
            "rows_in_file": self.rows_in_file,
            "payments_analysed": len(p),
            "vendors": int(p["vendor"].nunique()),
            "total_paid": float(p["amount"].sum()),
            "start": p["date"].min(),
            "end": p["date"].max(),
            "payments_flagged": int(flagged_rows),
            "pct_payments_flagged": round(100 * flagged_rows / max(len(p), 1), 2),
            "amount_flagged": float(flagged_amt),
            "vendors_flagged": int(e["vendor"].nunique()),
            "high_priority_vendors": int((self.vendor_ranking.get("priority") == "High").sum()),
        }


def run_analysis(
    raw: pd.DataFrame,
    mapping: dict[str, str],
    config: AnalysisConfig | None = None,
    restrict_to_coverage: bool = True,
    today: pd.Timestamp | None = None,
) -> AnalysisResult:
    cfg = config or AnalysisConfig()
    t: dict[str, float] = {}
    t0 = time.perf_counter()

    std, report = standardize(raw, mapping)
    raw_dupes = int(raw.duplicated().sum())
    std = add_vendor_keys(std)
    dq = dq_frame(run_quality_checks(std, report, raw_dupes, today))
    t["map_and_quality"] = time.perf_counter() - t0

    usable = std.dropna(subset=["vendor", "amount", "date"])
    window = find_coverage_window(usable)
    applied = bool(restrict_to_coverage and window is not None and window.excluded_rows > 0)
    analysed = usable[usable["date"].between(window.start, window.end)] if applied else usable
    analysed = analysed.reset_index(drop=True)
    mc = monthly_counts(usable)
    monthly = pd.DataFrame({"month": mc.index.to_timestamp(), "rows": mc.to_numpy()})
    monthly["analysed"] = (monthly["month"] >= window.start) & (monthly["month"] <= window.end) \
        if applied else True

    t1 = time.perf_counter()
    pay = prepare_pay(analysed)
    row_exc = run_row_tests(pay, cfg)
    t["row_tests"] = time.perf_counter() - t1

    t2 = time.perf_counter()
    variants = find_name_variants(analysed, cfg.name_similarity)
    t["name_variants"] = time.perf_counter() - t2

    t3 = time.perf_counter()
    benford_exc, vb = benford_vendor_exceptions(analysed, cfg)
    digits, mad, n = benford_table(analysed["amount"], digits=2)
    spikes = top_digit_spikes(analysed, digits) if n else pd.DataFrame()
    t["benford"] = time.perf_counter() - t3

    frames = [f for f in (row_exc, benford_exc, name_variant_exceptions(variants)) if not f.empty]
    exceptions = ensure_types(pd.concat(frames, ignore_index=True)) if frames else ensure_types(row_exc)
    ranking, breakdown = score_vendors(exceptions, analysed, cfg)
    t["total"] = time.perf_counter() - t0

    return AnalysisResult(
        config=cfg, mapping=mapping, payments=analysed, data_quality=dq, coverage=window,
        window_applied=applied, rows_in_file=len(raw), rows_excluded=len(raw) - len(analysed),
        exceptions=exceptions, vendor_ranking=ranking, score_breakdown=breakdown,
        name_variants=variants, benford_digits=digits, benford_mad=mad,
        benford_conformity=conformity(mad, 2) if n else "n/a", benford_n=n,
        benford_spikes=spikes, vendor_benford=vb, monthly_rows=monthly, timings={k: round(v, 2) for k, v in t.items()},
    )
