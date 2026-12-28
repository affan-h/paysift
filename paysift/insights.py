"""Plain-English headline findings, computed from an AnalysisResult.

Every number in these sentences comes from the result, so they can be
regenerated (and checked) at any time.
"""

from __future__ import annotations

import pandas as pd

from paysift.checks import TEST_LABELS
from paysift.config import MAIN_TESTS
from paysift.pipeline import AnalysisResult


def money(x: float) -> str:
    x = float(x)
    if abs(x) >= 1e9:
        return f"${x / 1e9:,.2f}B"
    if abs(x) >= 1e6:
        return f"${x / 1e6:,.1f}M"
    if abs(x) >= 1e3:
        return f"${x / 1e3:,.1f}K"
    return f"${x:,.2f}"


def test_summary(result: AnalysisResult) -> pd.DataFrame:
    e = result.exceptions
    if e.empty:
        return pd.DataFrame(columns=["test", "label", "type", "exceptions", "vendors", "amount"])
    g = e.groupby("test").agg(exceptions=("vendor", "size"), vendors=("vendor", "nunique"),
                              amount=("amount", lambda s: s.abs().sum())).reset_index()
    g.insert(1, "label", g["test"].map(TEST_LABELS))
    g.insert(2, "type", ["main" if t in MAIN_TESTS else "supporting" for t in g["test"]])
    g.loc[g["test"] == "name_variant", "amount"] = float("nan")  # flags a vendor, not a payment
    return g.sort_values(["type", "exceptions"], ascending=[True, False]).reset_index(drop=True)


# One plain-English sentence per test. {n} is the number of flags, {payments} is "payment" or "payments".
PLAIN_REASONS = {
    "duplicate_exact": "{n} {payments} repeated the same amount on the same day, as a separate payment. "
                       "The vendor may have been paid twice.",
    "duplicate_invoice": "{n} {payments} used an invoice number that had already been paid.",
    "duplicate_near": "{n} {payments} repeated the same amount within {near_days} days. "
                      "The invoice may have been submitted again.",
    "duplicate_lookalike": "{n} {payments} matched an amount paid to a vendor record with almost the same name. "
                           "One bill may have been paid to both.",
    "split_payment": "{n} {payments} stayed under the {limit} approval limit but added up past it within "
                     "{split_days} days. A purchase may have been split to avoid approval.",
    "just_below_threshold": "{n} {payments} came in just under the {limit} approval limit.",
    "vendor_outlier": "{n} {payments} {were} far larger than this vendor is normally paid.",
    "new_vendor_large": "The first payment to this vendor was unusually large, with no history to compare it to.",
    "name_variant": "Its name is almost identical to another vendor's, so it may be recorded twice.",
    "round_amount": "{n} large {payments} had a perfectly round amount, which is rare for real invoices.",
    "weekend_holiday": "{n} {payments} {were} dated on a weekend or public holiday.",
    "negative_amount": "{n} {credits} had no matching earlier payment.",
}


def plain_reasons(result: AnalysisResult, vendor: str) -> list[str]:
    """Why a vendor was flagged, in plain English, with the most important reason first."""
    cfg = result.config
    rows = result.score_breakdown[result.score_breakdown["vendor"] == vendor]
    reasons = []
    for row in rows.sort_values("points", ascending=False).to_dict(orient="records"):
        n = int(row["hits"])
        sentence = PLAIN_REASONS[row["test"]].format(
            n=f"{n:,}", payments="payment" if n == 1 else "payments", credits="credit" if n == 1 else "credits",
            were="was" if n == 1 else "were",
            limit=f"${cfg.approval_threshold:,.0f}", near_days=cfg.near_duplicate_days,
            split_days=cfg.split_window_days)
        reasons.append(sentence)
    return reasons


def headline_findings(result: AnalysisResult) -> list[str]:
    """The story of the file in a few sentences, most important first."""
    s, e, r = result.summary, result.exceptions, result.vendor_ranking
    vendor_paid = s["total_paid"] - s["institution_paid"]
    vendor_flagged = s["amount_flagged"] - s["amount_flagged_institutions"]
    out = [
        f"{s['payments_flagged']:,} of {s['payments_analysed']:,} payments ({s['pct_payments_flagged']}%) are on the "
        f"review list. {s['payments_several_signals']:,} of them were flagged by several tests, so start there.",
        f"For ordinary vendors that is {money(vendor_flagged)} of {money(vendor_paid)} paid "
        f"({vendor_flagged / max(vendor_paid, 1):.1%}). Pension funds, banks and public bodies are counted separately: "
        f"{money(s['amount_flagged_institutions'])} of {money(s['institution_paid'])}.",
    ]
    if s["high_priority_vendors"]:
        top = r.iloc[0]
        out.append(f"{s['high_priority_vendors']:,} of {s['vendors']:,} vendors are High priority. Start with "
                   f"{top['vendor']}, which triggered {top['tests_triggered']} of the 12 tests.")
    ordinary = r[(r["payee_type"] == "Vendor") & (r["flagged_amount"] > 0)]
    if len(ordinary) > 10:
        top10 = ordinary.nlargest(10, "flagged_amount")
        out.append(f"Ten vendors hold {top10['flagged_amount'].sum() / ordinary['flagged_amount'].sum():.0%} of the "
                   f"flagged vendor money, led by {top10.iloc[0]['vendor']} ({money(top10.iloc[0]['flagged_amount'])}).")

    dup = e[e["test"] == "duplicate_exact"]
    if len(dup):
        counts = dup["vendor"].value_counts().sort_index().sort_values(ascending=False, kind="stable")
        out.append(f"{len(dup):,} payments repeat the same vendor, amount and day as another payment, most often for "
                   f"{counts.index[0]} ({counts.iloc[0]:,}).")
    split = e[e["test"] == "split_payment"]
    if len(split):
        out.append(f"{split['group_key'].nunique():,} groups of payments stay under the "
                   f"${result.config.approval_threshold:,.0f} approval limit but add up past it.")
    if not result.name_variants.empty:
        nv = result.name_variants
        first = nv[nv["cluster_id"] == nv["cluster_id"].min()]["vendor"].head(2)
        out.append(f"{nv['cluster_id'].nunique():,} groups of vendors have almost identical names, such as "
                   f"{' and '.join(first)}.")
    if result.window_applied and result.coverage is not None:
        out.append(f"{result.coverage.excluded_rows:,} rows from months with incomplete data were left out.")
    return out


def findings_markdown(result: AnalysisResult, title: str, notes: str = "") -> str:
    lines = [f"# {title}", ""]
    if notes:
        lines += [notes, ""]
    lines += ["## Headline findings", ""] + [f"- {f}" for f in headline_findings(result)] + [""]
    lines += ["## Data quality", "", "| Check | Status | Rows | Detail |", "|---|---|---:|---|"]
    for row in result.data_quality.to_dict(orient="records"):
        lines.append(f"| {row['check']} | {row['status']} | {row['count']:,} | {row['detail']} |")
    lines += ["", "## Flags by test", "", "| Test | Type | Flags | Vendors | Amount |", "|---|---|---:|---:|---:|"]
    for row in test_summary(result).to_dict(orient="records"):
        amt = "" if pd.isna(row["amount"]) else money(row["amount"])
        lines.append(f"| {row['label']} | {row['type']} | {row['exceptions']:,} | {row['vendors']:,} | {amt} |")
    lines += ["", "## Top 10 vendors to review", "", "| Rank | Vendor | Score | Priority | Main reasons | Flagged |",
              "|---:|---|---:|---|---|---:|"]
    for row in result.vendor_ranking.head(10).to_dict(orient="records"):
        reasons = "; ".join(row["reasons"].split("; ")[:3])
        lines.append(f"| {row['rank']} | {row['vendor']} | {row['risk_score']} | {row['priority']} | "
                     f"{reasons} | {money(row['flagged_amount'])} |")
    if not result.benford_spikes.empty:
        lines += ["", "## Benford: most over-represented first two digits", "",
                  "| Digits | Count | Excess vs Benford | z | Most common amounts |", "|---:|---:|---:|---:|---|"]
        for row in result.benford_spikes.to_dict(orient="records"):
            lines.append(f"| {row['digits']} | {row['count']:,} | {row['excess_count']:,} | {row['z']} | "
                         f"{row['most_common_amounts']} |")
    lines += ["", "All flags are exceptions for review, not findings of fraud or error.", ""]
    return "\n".join(lines)
