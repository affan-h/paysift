"""End-to-end analysis: raw file -> standard data -> quality -> tests -> ranking."""

from __future__ import annotations

import time
from collections.abc import Callable
from dataclasses import dataclass, field
from functools import cached_property

import pandas as pd

from paysift.benford import benford_table, conformity, top_digit_spikes
from paysift.checks import no_step, run_tests
from paysift.config import SEVERAL_SIGNALS, AnalysisConfig
from paysift.mapping import standardize
from paysift.payments import combine_lines
from paysift.quality import (
    CoverageWindow,
    dq_frame,
    find_coverage_window,
    is_cancelled,
    monthly_counts,
    run_quality_checks,
)
from paysift.scoring import review_list, score_vendors
from paysift.vendors import add_vendor_keys, find_name_variants


@dataclass
class AnalysisResult:
    config: AnalysisConfig
    mapping: dict[str, str]
    payments: pd.DataFrame          # one row per payment, standard columns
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
    monthly_rows: pd.DataFrame = field(default_factory=pd.DataFrame)  # whole file, for the coverage chart
    timings: dict[str, float] = field(default_factory=dict)

    @cached_property
    def summary(self) -> dict:
        p = self.payments
        flagged = review_list(self.exceptions)
        institution = flagged["vendor"].isin(p.loc[p["payee_type"] == "Institution", "vendor"])
        return {
            "rows_in_file": self.rows_in_file,
            "lines_analysed": int(p["lines"].sum()),
            "payments_analysed": len(p),
            "vendors": int(p["vendor"].nunique()),
            "total_paid": round(float(p["amount"].sum()), 2),
            "institution_paid": round(float(p.loc[p["payee_type"] == "Institution", "amount"].sum()), 2),
            "placeholder_payments": int((p["payee_type"] == "Placeholder").sum()),
            "placeholder_paid": round(float(p.loc[p["payee_type"] == "Placeholder", "amount"].sum()), 2),
            "start": p["date"].min(),
            "end": p["date"].max(),
            "payments_flagged": len(flagged),
            "payments_several_signals": int((flagged["points"] >= SEVERAL_SIGNALS).sum()),
            "pct_payments_flagged": round(100 * len(flagged) / max(len(p), 1), 2),
            "amount_flagged": round(float(flagged["amount"].sum()), 2),
            "amount_flagged_institutions": round(float(flagged.loc[institution, "amount"].sum()), 2),
            "vendors_flagged": int(flagged["vendor"].nunique()),
            "high_priority_vendors": int((self.vendor_ranking["priority"] == "High").sum()),
        }


def run_analysis(
    raw: pd.DataFrame,
    mapping: dict[str, str],
    config: AnalysisConfig | None = None,
    restrict_to_coverage: bool = True,
    today: pd.Timestamp | None = None,
    step: Callable = no_step,
) -> AnalysisResult:
    """Run everything. `step(doing)` is called when a step starts and `step(doing, result)` when it ends,
    so the app can show the progress."""
    cfg = config or AnalysisConfig()
    t: dict[str, float] = {}
    t0 = time.perf_counter()

    step("Read the file")
    std, report = standardize(raw, mapping)
    step("Read the file", f"{len(raw):,} rows")
    step("Check the data quality")
    raw_dupes = int(raw.duplicated().sum())
    std = add_vendor_keys(std)
    dq = dq_frame(run_quality_checks(std, report, raw_dupes, today))
    t["map_and_quality"] = time.perf_counter() - t0
    concerns = int(dq["status"].isin(["warn", "fail"]).sum())
    step("Check the data quality", f"{len(dq)} checks, {concerns} need attention")
    step("Add up the lines of each payment")

    usable = std.dropna(subset=["vendor", "amount", "date"])
    if "status" in usable:
        usable = usable[~is_cancelled(usable["status"])]
    window = find_coverage_window(usable)
    applied = bool(restrict_to_coverage and window is not None and window.excluded_rows > 0)
    analysed = usable[usable["date"].between(window.start, window.end)] if applied else usable
    if analysed.empty:
        raise ValueError("No usable payments were found. Check the vendor, amount and date columns.")
    payments, lines = combine_lines(analysed)
    payments["first_seen"] = payments["vendor"].map(usable.groupby("vendor")["date"].min())  # whole file
    mc = monthly_counts(usable)
    monthly = pd.DataFrame({"month": mc.index.to_timestamp(), "rows": mc.to_numpy()})
    monthly["analysed"] = (monthly["month"] >= window.start) & (monthly["month"] <= window.end) \
        if applied else True

    left_out = f", {len(raw) - len(analysed):,} unusable or incomplete rows left out" if len(raw) > len(analysed) else ""
    step("Add up the lines of each payment", f"{len(payments):,} payments{left_out}")

    # catch-all names stay in the totals but are not tested (see vendors.PLACEHOLDER)
    testable = payments[payments["payee_type"] != "Placeholder"]
    t1 = time.perf_counter()
    step("Compare vendor names")
    variants = find_name_variants(testable, cfg.name_similarity)
    step("Compare vendor names", f"{testable['vendor'].nunique():,} vendors, {len(variants):,} with a look-alike")
    t["name_matching"] = time.perf_counter() - t1

    t2 = time.perf_counter()
    exceptions = run_tests(testable, lines[lines["payee_type"] != "Placeholder"], variants, cfg, step)
    step("Rank the vendors")
    ranking, breakdown = score_vendors(exceptions, payments)
    step("Rank the vendors", f"{int((ranking['priority'] == 'High').sum()):,} high priority")
    t["tests_and_ranking"] = time.perf_counter() - t2

    digits, mad, n = benford_table(payments["amount"], digits=2)
    spikes = top_digit_spikes(payments, digits) if n else pd.DataFrame()
    t["total"] = time.perf_counter() - t0

    return AnalysisResult(
        config=cfg, mapping=mapping, payments=payments, data_quality=dq, coverage=window,
        window_applied=applied, rows_in_file=len(raw), rows_excluded=len(raw) - len(analysed),
        exceptions=exceptions, vendor_ranking=ranking, score_breakdown=breakdown,
        name_variants=variants, benford_digits=digits, benford_mad=mad,
        benford_conformity=conformity(mad, 2) if n else "n/a", benford_n=n,
        benford_spikes=spikes, monthly_rows=monthly, timings={k: round(v, 2) for k, v in t.items()},
    )
