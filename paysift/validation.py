"""Score the tests against planted anomalies (synthetic data only)."""

from __future__ import annotations

import numpy as np
import pandas as pd

from paysift.checks import TEST_LABELS
from paysift.pipeline import AnalysisResult

# Which planted anomaly types each test is meant to catch.
TARGETS = {
    "duplicate_exact": {"duplicate_exact"},
    "duplicate_invoice": {"duplicate_exact", "duplicate_near"},
    "duplicate_near": {"duplicate_near"},
    "split_payment": {"split_payment"},
    "just_below_threshold": {"just_below_threshold"},
    "vendor_outlier": {"vendor_outlier"},
    "new_vendor_large": {"new_vendor_large"},
    "round_amount": {"round_amount"},
    "weekend_holiday": {"weekend_holiday"},
    "negative_amount": {"negative_amount"},
}


def row_level_metrics(result: AnalysisResult, labels: pd.Series) -> pd.DataFrame:
    """Precision / recall per row-level test.

    labels: anomaly label per original row, indexed by row_id ('' = normal).
    `flags_on_other_planted` counts flags that land on a row planted for a
    different test (e.g. two duplicate payments that also look like a split):
    they are counted as false positives in precision, but are not background
    noise.
    """
    rows = []
    exc = result.exceptions.dropna(subset=["row_id"])
    for test, targets in TARGETS.items():
        flagged = set(exc.loc[exc["test"] == test, "row_id"].astype(int))
        truth = set(labels.index[labels.isin(targets)])
        tp = len(flagged & truth)
        other = len([r for r in flagged - truth if labels.get(r, "") != ""])
        rows.append({
            "test": test, "label": TEST_LABELS[test], "planted": len(truth), "flagged": len(flagged),
            "true_positives": tp, "flags_on_other_planted": other,
            "precision": round(tp / len(flagged), 3) if flagged else np.nan,
            "recall": round(tp / len(truth), 3) if truth else np.nan,
        })
    return pd.DataFrame(rows)


def vendor_level_metrics(result: AnalysisResult, planted: dict[str, set[str]]) -> pd.DataFrame:
    """Precision / recall for the two vendor-level tests."""
    exc = result.exceptions
    rows = []
    for test in ("benford_vendor", "name_variant"):
        flagged = set(exc.loc[exc["test"] == test, "vendor"])
        truth = {v for v, labs in planted.items() if test in labs}
        tp = len(flagged & truth)
        rows.append({
            "test": test, "label": TEST_LABELS[test], "planted": len(truth), "flagged": len(flagged),
            "true_positives": tp,
            "precision": round(tp / len(flagged), 3) if flagged else np.nan,
            "recall": round(tp / len(truth), 3) if truth else np.nan,
        })
    return pd.DataFrame(rows)


def ranking_metrics(result: AnalysisResult, planted: dict[str, set[str]]) -> dict:
    """How well the vendor risk score puts planted vendors at the top.

    'Risky' vendors are those with a planted anomaly other than an unmatched credit
    (credits are planted on random vendors as a low-weight signal).
    """
    ranking = result.vendor_ranking
    all_vendors = result.payments["vendor"].unique()
    risky = {v for v, labs in planted.items() if labs - {"negative_amount"}}
    scores = ranking.set_index("vendor")["risk_score"].reindex(all_vendors).fillna(0)
    y = pd.Series([v in risky for v in all_vendors], index=all_vendors)
    order = scores.sort_values(ascending=False).index
    out = {"vendors": len(all_vendors), "risky_vendors": len(risky)}
    for k in (10, 25, 50):
        out[f"precision_at_{k}"] = round(float(y[order[:k]].mean()), 3)
    out[f"recall_at_{len(risky)}"] = round(float(y[order[:len(risky)]].sum() / len(risky)), 3)
    # ROC AUC via the rank-sum (Mann-Whitney) formula: probability a random
    # risky vendor scores higher than a random normal one.
    r = scores.rank(method="average")
    n_pos, n_neg = int(y.sum()), int((~y).sum())
    out["roc_auc"] = round(float((r[y].sum() - n_pos * (n_pos + 1) / 2) / (n_pos * n_neg)), 3)
    high = set(ranking.loc[ranking["priority"] == "High", "vendor"])
    out["high_priority_vendors"] = len(high)
    out["high_priority_that_are_risky"] = len(high & risky)
    return out
