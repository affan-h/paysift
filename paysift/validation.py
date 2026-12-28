"""Score the tests, the review list and the ranking against planted problems (made-up data only)."""

from __future__ import annotations

import numpy as np
import pandas as pd

from paysift.checks import TEST_LABELS
from paysift.config import MAIN_TESTS, SEVERAL_SIGNALS
from paysift.pipeline import AnalysisResult
from paysift.scoring import review_list

# Which planted problems each test is meant to catch. A payment repeated on the same day or later
# is also a duplicate invoice, because it pays the same invoice twice.
TARGETS = {t: {t} for t in TEST_LABELS if t != "name_variant"}
TARGETS["duplicate_invoice"] = {"duplicate_exact", "duplicate_near"}
MAIN_PROBLEMS = {t for t in MAIN_TESTS if t != "duplicate_invoice"}


def counts_per_test(result: AnalysisResult, labels: pd.Series, planted: dict[str, set[str]]) -> pd.DataFrame:
    """Planted, flagged and correct counts per test. `labels`: planted problem per payment row_id."""
    e = result.exceptions
    rows = []
    for test in TEST_LABELS:
        if test == "name_variant":
            flagged = set(e.loc[e["test"] == test, "vendor"])
            truth = {v for v, problems in planted.items() if test in problems}
        else:
            flagged = set(e.loc[e["test"] == test, "row_id"])
            truth = set(labels.index[labels.isin(TARGETS[test])])
        rows.append((test, len(truth), len(flagged), len(flagged & truth)))
    return pd.DataFrame(rows, columns=["test", "planted", "flagged", "correct"]).set_index("test")


def review_list_counts(result: AnalysisResult, labels: pd.Series) -> dict:
    """The payment review list as a whole. A flag on any planted payment is counted as correct."""
    listed = review_list(result.exceptions)
    flagged = set(listed["row_id"])
    several = set(listed.loc[listed["points"] >= SEVERAL_SIGNALS, "row_id"])
    # the same without invoice numbers, which public city data does not have
    no_inv = review_list(result.exceptions[result.exceptions["test"] != "duplicate_invoice"])
    several_no_inv = set(no_inv.loc[no_inv["points"] >= SEVERAL_SIGNALS, "row_id"])
    any_problem = set(labels.index[labels != ""])
    main_problem = set(labels.index[labels.isin(MAIN_PROBLEMS)])
    return {"flagged": len(flagged), "correct": len(flagged & any_problem),
            "several": len(several), "several_correct": len(several & any_problem),
            "several_no_invoice": len(several_no_inv),
            "several_no_invoice_correct": len(several_no_inv & any_problem),
            "several_main_found": len(several & main_problem),
            "main_planted": len(main_problem), "main_found": len(flagged & main_problem)}


def ranking_quality(scores: pd.Series, has_problem: pd.Series) -> dict:
    """How well a score puts problem vendors first. AUC = chance that a random problem vendor
    outranks a random clean one (0.5 is a coin toss)."""
    truth = has_problem.loc[scores.index].to_numpy()
    order = np.argsort(-scores.to_numpy(), kind="stable")
    ranks = scores.rank().to_numpy()
    n_yes, n_no = truth.sum(), (~truth).sum()
    return {"top_10": truth[order[:10]].mean(), "top_25": truth[order[:25]].mean(),
            "top_50": truth[order[:50]].mean(),
            "auc": (ranks[truth].sum() - n_yes * (n_yes + 1) / 2) / (n_yes * n_no)}


def compare_rankings(result: AnalysisResult, planted: dict[str, set[str]]) -> tuple[dict, dict]:
    """PaySift's ranking next to simple alternatives. Returns (quality per ranking, base facts)."""
    vendors = result.payments.groupby("vendor")["amount"].agg(["size", "sum"])
    has_problem = pd.Series(vendors.index.isin(planted), index=vendors.index)
    r = result.vendor_ranking.set_index("vendor").reindex(vendors.index)
    scores = {
        "PaySift score": -r["rank"].fillna(len(vendors) + 1),
        "Number of different tests": r["tests_triggered"].fillna(0),
        "Number of flags": result.exceptions.groupby("vendor").size().reindex(vendors.index).fillna(0),
        "Flagged amount": r["flagged_amount"].fillna(0),
        "Total paid": vendors["sum"],
        "Number of payments": vendors["size"],
    }
    high = r.index[r["priority"] == "High"]
    facts = {"vendors": len(vendors), "problem_vendors": int(has_problem.sum()), "high": len(high),
             "high_correct": int(has_problem.loc[high].sum())}
    return {name: ranking_quality(s, has_problem) for name, s in scores.items()}, facts
