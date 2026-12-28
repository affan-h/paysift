"""Measure accuracy on made-up ledgers with planted problems.

    python scripts/validate.py

Seeds 1-5 are for tuning: the scoring rule and the split and duplicate settings were chosen on them.
The published numbers come only from seeds 301-310, which were not used for any decision.
(Seeds 101-110 and 201-210 scored earlier versions, so they were retired once their results had been seen.)
Do not tune anything on the test seeds.

Writes results/validation.json and .md, and the seed-301 ledger the app uses as a demo.
"""

from __future__ import annotations

import json
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

from paysift import AnalysisConfig, run_analysis  # noqa: E402
from paysift.checks import TEST_LABELS, connect, split_payment  # noqa: E402
from paysift.config import MAIN_TESTS  # noqa: E402
from paysift.demo import DATASETS  # noqa: E402
from paysift.synthetic import generate  # noqa: E402
from paysift.validation import (  # noqa: E402
    compare_rankings,
    counts_per_test,
    ranking_quality,
    review_list_counts,
)

TUNING_SEEDS = range(1, 6)
TEST_SEEDS = range(301, 311)

# Version 1 of the score, kept only as a comparison.
OLD_WEIGHTS = {"duplicate_exact": 25, "duplicate_invoice": 30, "duplicate_near": 15, "split_payment": 20,
               "just_below_threshold": 10, "vendor_outlier": 15, "new_vendor_large": 10, "name_variant": 10,
               "round_amount": 5, "weekend_holiday": 5, "negative_amount": 3}

SPLIT_RULES = {
    "Under the limit each, over it together, within 5 days": {"split_max_probability": 1.01},
    "+ unusual for this vendor (under 5% likely)": {"split_max_probability": 0.05},
    "+ very unusual (under 0.5% likely, default)": {},
}


def evaluate(seed: int) -> dict:
    """Generate one ledger, analyse it without the labels, then compare with the labels."""
    df, planted = generate(seed)
    result = run_analysis(df.drop(columns="anomaly"), DATASETS["synthetic"].mapping, restrict_to_coverage=False,
                          today=pd.Timestamp("2026-01-01"))
    labels = pd.Series(df["anomaly"].to_numpy(), index=range(1, len(df) + 1)).loc[result.payments["row_id"]]
    rankings, facts = compare_rankings(result, planted)

    b = result.score_breakdown
    old = (b["test"].map(OLD_WEIGHTS) * (1 + np.minimum(1, np.log10(b["hits"])))).groupby(b["vendor"]).sum()
    vendors = result.payments.groupby("vendor").size().index
    rankings["Version 1 (hand-picked weights)"] = ranking_quality(
        old.reindex(vendors).fillna(0), pd.Series(vendors.isin(planted), index=vendors))

    con = connect(result.payments)
    truth = set(labels.index[labels == "split_payment"])
    splits = {}
    for name, settings in SPLIT_RULES.items():
        flagged = set(split_payment(con, AnalysisConfig(**settings))["row_id"])
        splits[name] = {"flagged": len(flagged), "correct": len(flagged & truth), "planted": len(truth)}
    return {"payments": len(result.payments), "planted": int((labels != "").sum()), "facts": facts,
            "tests": counts_per_test(result, labels, planted), "review": review_list_counts(result, labels),
            "rankings": pd.DataFrame(rankings).T, "splits": pd.DataFrame(splits).T}


def summarise(runs: list[dict]) -> dict:
    """Add up the counts over all seeds, and keep the worst and best seed for each test."""
    n = len(runs)
    total = sum(r["tests"] for r in runs)
    precision = pd.concat([r["tests"]["correct"] / r["tests"]["flagged"] for r in runs], axis=1)
    recall = pd.concat([r["tests"]["correct"] / r["tests"]["planted"] for r in runs], axis=1)
    tests = [{"test": t, "label": TEST_LABELS[t], "main": t in MAIN_TESTS, **{k: int(v) for k, v in row.items()},
              "precision": row["correct"] / row["flagged"], "recall": row["correct"] / row["planted"],
              "precision_range": [precision.loc[t].min(), precision.loc[t].max()],
              "recall_range": [recall.loc[t].min(), recall.loc[t].max()]} for t, row in total.iterrows()]
    review = pd.DataFrame([r["review"] for r in runs]).sum()
    facts = pd.DataFrame([r["facts"] for r in runs]).sum()
    splits = sum(r["splits"] for r in runs)
    rankings = sum(r["rankings"] for r in runs) / n
    return {
        "ledgers": n, "payments": sum(r["payments"] for r in runs), "planted": sum(r["planted"] for r in runs),
        "review_list": {**{k: int(v) for k, v in review.items()}, "precision": review["correct"] / review["flagged"],
                        "recall": review["main_found"] / review["main_planted"],
                        "several_precision": review["several_correct"] / review["several"],
                        "several_no_invoice_precision": review["several_no_invoice_correct"]
                        / review["several_no_invoice"],
                        "one_signal_precision": (review["correct"] - review["several_correct"])
                        / (review["flagged"] - review["several"]),
                        "base_rate": sum(r["planted"] for r in runs) / sum(r["payments"] for r in runs)},
        "vendors": {**{k: int(v) for k, v in facts.items()}, "base_rate": facts["problem_vendors"] / facts["vendors"],
                    "high_precision": facts["high_correct"] / facts["high"],
                    "high_recall": facts["high_correct"] / facts["problem_vendors"]},
        "tests": tests,
        "rankings": rankings.sort_values("auc", ascending=False).rename_axis("ranking").reset_index()
        .to_dict(orient="records"),
        "splits": splits.assign(false_alarms=splits["flagged"] - splits["correct"],
                                precision=splits["correct"] / splits["flagged"],
                                recall=splits["correct"] / splits["planted"]).rename_axis("rule").reset_index()
        .to_dict(orient="records"),
    }


def report(v: dict) -> str:
    r, w = v["review_list"], v["vendors"]
    lines = [
        "# How accurate is PaySift?", "",
        f"Generated by `scripts/validate.py` on {v['ledgers']} made-up ledgers (seeds 301-310) with "
        f"{v['payments']:,} payments in total, {v['planted']:,} of them planted problems. No rule or threshold was "
        "chosen using these ledgers. The rules were tuned on five others (seeds 1-5).", "",
        "**Read this first:** the ledgers are made up. They show how the rules behave when the answers are known, "
        "not how accurate PaySift is on a real city's payments.", "",
        "## The payment review list", "",
        f"- {r['precision']:.0%} of payments on the list were planted problems, against {r['base_rate']:.1%} of all "
        f"payments: {r['precision'] / r['base_rate']:.0f} times better than checking at random.",
        f"- It found {r['recall']:.0%} of the planted duplicates, splits and unusually large payments.",
        f"- **Payments flagged by several tests: {r['several_precision']:.0%} were planted problems** "
        f"({r['several_correct']:,} of {r['several']:,}). With only one signal it was {r['one_signal_precision']:.0%}. "
        "So the list shows payments with several signals first.",
        f"- Public city data has no invoice numbers. Without the invoice test, {r['several_no_invoice_precision']:.0%} "
        f"of payments with several signals were right ({r['several_no_invoice_correct']:,} of "
        f"{r['several_no_invoice']:,}).", "",
        "## Each test", "",
        "Precision = share of flags that were right. Recall = share of planted problems found. "
        "Ranges are the worst and best ledger.", "",
        "| Test | Type | Planted | Flagged | Correct | Precision (range) | Recall (range) |",
        "|---|---|---:|---:|---:|---:|---:|",
    ]
    lines += [f"| {t['label']} | {'main' if t['main'] else 'supporting'} | {t['planted']:,} | {t['flagged']:,} | "
              f"{t['correct']:,} | {t['precision']:.0%} ({t['precision_range'][0]:.0%}-{t['precision_range'][1]:.0%}) | "
              f"{t['recall']:.0%} ({t['recall_range'][0]:.0%}-{t['recall_range'][1]:.0%}) |" for t in v["tests"]]
    lines += ["", "## Vendor ranking against simple alternatives", "",
              f"{w['base_rate']:.0%} of vendors had a planted problem, so a random list would score {w['base_rate']:.0%}. "
              f"{w['high_precision']:.0%} of High vendors had a problem, and High contained {w['high_recall']:.0%} of all "
              "problem vendors.", "",
              "| Ranked by | Top 10 | Top 25 | Top 50 | AUC |", "|---|---:|---:|---:|---:|"]
    lines += [f"| {x['ranking']} | {x['top_10']:.0%} | {x['top_25']:.0%} | {x['top_50']:.0%} | {x['auc']:.3f} |"
              for x in v["rankings"]]
    lines += ["", "## Split payments, one condition at a time", "",
              "| Rule | Flagged | Correct | False alarms | Precision | Recall |", "|---|---:|---:|---:|---:|---:|"]
    lines += [f"| {x['rule']} | {x['flagged']:,} | {x['correct']:,} | {x['false_alarms']:,} | {x['precision']:.0%} | "
              f"{x['recall']:.0%} |" for x in v["splits"]]
    return "\n".join(lines) + "\n"


def main() -> None:
    with ProcessPoolExecutor(max_workers=4) as pool:
        v = summarise(list(pool.map(evaluate, TEST_SEEDS)))
    (ROOT / "results" / "validation.json").write_text(json.dumps(v, indent=2, default=float))
    (ROOT / "results" / "validation.md").write_text(report(v))
    demo, _ = generate(TEST_SEEDS[0])
    demo.drop(columns="anomaly").to_csv(ROOT / "data" / "demo" / "synthetic_payments.csv", index=False)
    labels = demo.loc[demo["anomaly"] != "", ["payment_id", "vendor_name", "anomaly"]].drop_duplicates()
    labels.to_csv(ROOT / "data" / "demo" / "synthetic_labels.csv", index=False)
    print(report(v))


if __name__ == "__main__":
    main()
