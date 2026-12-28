"""Rank vendors so a reviewer knows where to start.

    score = 2 points for each main test the vendor triggers
          + 1 point for each supporting test

    High = 4 or more, Medium = 2 or 3, Low = 0 or 1. Ties are ordered by flagged amount.

One adjustment keeps this fair to busy vendors: a vendor with 5,000 payments will trip
almost every test at least once. So a test only earns points if the vendor is flagged
more often than the average vendor (flags per payment above the file's overall rate).

An earlier version used hand-picked weights for each test. A plain count of tests ranked
vendors better, so the weights were dropped (see docs/methodology.md).
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from paysift.checks import TEST_LABELS, TEST_SHORT
from paysift.config import MAIN_POINTS, MAIN_TESTS, SUPPORTING_POINTS

RANKING_COLUMNS = ["rank", "vendor", "payee_type", "risk_score", "priority", "tests_triggered", "reasons",
                   "flagged_payments", "flagged_amount", "payments", "total_paid", "raw_names"]
BREAKDOWN_COLUMNS = ["vendor", "test", "test_label", "hits", "above_average", "points"]


def priority(score: float) -> str:
    return "High" if score >= 4 else "Medium" if score >= 2 else "Low"


def review_list(exceptions: pd.DataFrame) -> pd.DataFrame:
    """The payments worth reviewing, best evidence first. Each payment appears once.

    A payment is listed if a main test flags it. It gets the same points as vendors do: 2 per main
    test and 1 per supporting test. Payments flagged by several tests are far more often real problems.
    """
    e = exceptions.dropna(subset=["row_id"]).drop_duplicates(["row_id", "test"])
    is_main = e["test"].isin(MAIN_TESTS)
    e = e.assign(points=np.where(is_main, MAIN_POINTS, SUPPORTING_POINTS), label=e["test"].map(TEST_SHORT))
    e = e[e["row_id"].isin(e.loc[is_main, "row_id"])]
    out = e[e["test"].isin(MAIN_TESTS)].drop_duplicates("row_id")[["row_id", "vendor", "date", "amount"]]
    e = e.assign(label=e["label"].astype(object), detail=e["detail"].astype(object))  # quicker to join
    by_payment = e.groupby("row_id")
    out["points"] = out["row_id"].map(by_payment["points"].sum()).astype(int)
    out["tests"] = out["row_id"].map(by_payment["label"].agg("; ".join))
    out["why"] = out["row_id"].map(by_payment["detail"].agg("; ".join))
    return out.sort_values(["points", "amount", "row_id"], ascending=[False, False, True], ignore_index=True)


def score_vendors(exceptions: pd.DataFrame, payments: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Return (vendor ranking, points per vendor and test)."""
    if exceptions.empty:
        return pd.DataFrame(columns=RANKING_COLUMNS), pd.DataFrame(columns=BREAKDOWN_COLUMNS)
    vendors = payments.groupby("vendor").agg(
        payee_type=("payee_type", "first"), payments=("amount", "size"), total_paid=("amount", "sum"),
        raw_names=("vendor_raw", lambda s: " | ".join(sorted(s.dropna().unique())[:3])),
    )

    b = exceptions.groupby(["vendor", "test"]).size().rename("hits").reset_index()
    overall_rate = b.groupby("test")["hits"].transform("sum") / len(payments)
    b["above_average"] = (b["hits"] / b["vendor"].map(vendors["payments"]) > overall_rate).astype(bool)
    full_points = np.where(b["test"].isin(MAIN_TESTS), MAIN_POINTS, SUPPORTING_POINTS)
    b["points"] = np.where(b["above_average"], full_points, 0)
    b["test_label"] = b["test"].map(TEST_LABELS)
    b = b.sort_values(["vendor", "points", "hits"], ascending=[True, False, False])[BREAKDOWN_COLUMNS]

    v = b.groupby("vendor").agg(risk_score=("points", "sum"), tests_triggered=("test", "size"))
    v["reasons"] = (b["test_label"] + " (" + b["hits"].astype(str) + ")").groupby(b["vendor"]).agg("; ".join)
    to_review = review_list(exceptions).groupby("vendor")["amount"].agg(["size", "sum"])
    v["flagged_payments"] = to_review["size"].reindex(v.index).fillna(0).astype(int)
    v["flagged_amount"] = to_review["sum"].reindex(v.index).fillna(0.0)
    v = v.join(vendors).reset_index()
    v["priority"] = v["risk_score"].map(priority)
    v = v.sort_values(["risk_score", "flagged_amount", "vendor"], ascending=[False, False, True])
    v.insert(0, "rank", np.arange(1, len(v) + 1))
    return v[RANKING_COLUMNS].reset_index(drop=True), b.reset_index(drop=True)
