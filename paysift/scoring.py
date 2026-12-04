"""Turn exceptions into a ranked list of vendors to review first.

The score is a transparent points table, not a model:

    test points  = weight x (1 + min(1, log10(hits)))
                   -> 1 hit earns the weight, 10+ hits earn 2x the weight
    materiality  = up to 20 points, by the vendor's flagged dollars
                   (percentile rank among flagged vendors)
    risk score   = sum of test points + materiality

Why this shape:
* Tests that are stronger evidence (duplicate invoices, splits) carry more
  weight than weak signals (weekend dates, round numbers).
* Repeat hits matter, but with diminishing returns, so a vendor with 500
  weekend payments does not outrank one with a duplicate invoice.
* Auditors care about money, so larger flagged amounts move a vendor up.

Every score can be broken down line by line (see `breakdown`).
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from paysift.checks import TEST_LABELS
from paysift.config import AnalysisConfig

HIGH, MEDIUM, LOW = "High", "Medium", "Low"


def priority(score: float) -> str:
    """High >= 75: e.g. a strong test (duplicate, split) repeated 10+ times plus other
    evidence and material dollars. Medium >= 40: e.g. one strong test plus material
    dollars. Everything else is Low."""
    if score >= 75:
        return HIGH
    if score >= 40:
        return MEDIUM
    return LOW


def score_vendors(
    exceptions: pd.DataFrame, analysed: pd.DataFrame, cfg: AnalysisConfig
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Return (vendor ranking, per-vendor-per-test breakdown)."""
    weights = cfg.weights.model_dump()
    paid = analysed.groupby("vendor").agg(
        payments=("amount", "size"), total_paid=("amount", "sum"),
        raw_names=("vendor_raw", lambda s: " | ".join(sorted(s.dropna().unique())[:3])),
    )
    if exceptions.empty:
        empty = pd.DataFrame(columns=["rank", "vendor", "risk_score", "priority"])
        return empty, pd.DataFrame(columns=["vendor", "test", "hits", "points"])

    bd = exceptions.groupby(["vendor", "test"]).size().rename("hits").reset_index()
    bd["weight"] = bd["test"].map(weights).fillna(0)
    bd["points"] = (bd["weight"] * (1 + np.minimum(1, np.log10(bd["hits"])))).round(1)
    bd["test_label"] = bd["test"].map(TEST_LABELS)

    # flagged dollars: each flagged payment counted once even if several tests hit it
    rows = exceptions.dropna(subset=["row_id"]).drop_duplicates("row_id")
    flagged = rows.groupby("vendor")["amount"].apply(lambda s: s.abs().sum()).rename("flagged_amount")
    flagged_n = rows.groupby("vendor").size().rename("flagged_payments")

    v = bd.groupby("vendor").agg(test_points=("points", "sum"), tests_triggered=("test", "nunique"))
    v = v.join(flagged).join(flagged_n).join(paid)
    v[["flagged_amount", "flagged_payments"]] = v[["flagged_amount", "flagged_payments"]].fillna(0)
    v["materiality_points"] = (
        cfg.materiality_points * v["flagged_amount"].rank(pct=True, method="max")
    ).where(v["flagged_amount"] > 0, 0).round(1)
    v["risk_score"] = (v["test_points"] + v["materiality_points"]).round(1)
    v["priority"] = v["risk_score"].map(priority)
    v["pct_of_vendor_spend_flagged"] = (
        100 * v["flagged_amount"] / v["total_paid"].abs().replace(0, np.nan)
    ).round(1)

    top_reasons = (
        bd.sort_values("points", ascending=False)
        .groupby("vendor")
        .apply(lambda g: "; ".join(f"{l} ({h})" for l, h in zip(g["test_label"], g["hits"])),
               include_groups=False)
        .rename("reasons")
    )
    v = v.join(top_reasons).reset_index()
    v = v.sort_values(["risk_score", "flagged_amount"], ascending=False).reset_index(drop=True)
    v.insert(0, "rank", np.arange(1, len(v) + 1))
    cols = ["rank", "vendor", "risk_score", "priority", "tests_triggered", "reasons", "flagged_payments",
            "flagged_amount", "payments", "total_paid", "pct_of_vendor_spend_flagged", "test_points",
            "materiality_points", "raw_names"]
    return v[cols], bd.sort_values(["vendor", "points"], ascending=[True, False]).reset_index(drop=True)
