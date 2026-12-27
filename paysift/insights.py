"""Plain-English headline findings, computed from an AnalysisResult.

Every number in these sentences comes from the result, so they can be
regenerated (and checked) at any time.
"""

from __future__ import annotations

import pandas as pd

from paysift.checks import TEST_LABELS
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
        return pd.DataFrame(columns=["test", "label", "exceptions", "vendors", "amount"])
    g = e.groupby("test").agg(exceptions=("vendor", "size"), vendors=("vendor", "nunique"),
                              amount=("amount", lambda s: s.abs().sum())).reset_index()
    g.insert(1, "label", g["test"].map(TEST_LABELS))
    g.loc[g["test"].isin(["benford_vendor", "name_variant"]), "amount"] = float("nan")  # vendor totals
    return g.sort_values("exceptions", ascending=False).reset_index(drop=True)


# One plain-English sentence per test. {n} is the number of flags, {payments} is "payment" or "payments".
PLAIN_REASONS = {
    "duplicate_exact": "{n} {payments} repeated the same amount on the same day, on a different payment document. "
                       "The vendor may have been paid twice.",
    "duplicate_invoice": "{n} {payments} used an invoice number that had already been paid.",
    "duplicate_near": "{n} {payments} repeated the same amount within {near_days} days. "
                      "The invoice may have been submitted again.",
    "split_payment": "{n} {payments} stayed under the {limit} approval limit but added up past it within "
                     "{split_days} days. A purchase may have been split to avoid approval.",
    "just_below_threshold": "{n} {payments} came in just under the {limit} approval limit.",
    "vendor_outlier": "{n} {payments} {were} far larger than this vendor is normally paid.",
    "new_vendor_large": "The first payment to this vendor was unusually large, with no history to compare it to.",
    "benford_vendor": "The first digits of its amounts do not follow the usual pattern (Benford's Law). "
                      "Fixed prices can also cause this.",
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
    s = result.summary
    e, r = result.exceptions, result.vendor_ranking
    out = []
    scope = (f"Analysed {s['payments_analysed']:,} payments to {s['vendors']:,} vendors worth "
             f"{money(s['total_paid'])}, {s['start']:%d %b %Y} to {s['end']:%d %b %Y}.")
    if result.window_applied and result.coverage is not None:
        scope += (f" {result.coverage.excluded_rows:,} rows outside the best-covered period were "
                  f"left out by the data quality step.")
    out.append(scope)
    out.append(f"{s['payments_flagged']:,} payments ({s['pct_payments_flagged']}%) worth "
               f"{money(s['amount_flagged'])} are exceptions for review, across {s['vendors_flagged']:,} "
               f"vendors; {s['high_priority_vendors']:,} vendors are High priority.")

    rows = e.dropna(subset=["row_id"])
    if len(rows):
        by = rows.groupby(["test", "vendor"]).size().sort_values(ascending=False)
        (t, v), n = by.index[0], int(by.iloc[0])
        if n / len(rows) >= 0.2:
            out.append(f"One source dominates: {n:,} of {len(rows):,} row-level exceptions "
                       f"({n / len(rows):.0%}) are '{TEST_LABELS[t]}' for {v}. Worth confirming these "
                       f"rows belong in scope before reviewing the rest.")

    if not r.empty:
        top = r.iloc[0]
        out.append(f"Top of the review list: {top['vendor']} (score {top['risk_score']}, "
                   f"{top['tests_triggered']} tests: {'; '.join(top['reasons'].split('; ')[:2])}).")
        by_amt = r.nlargest(10, "flagged_amount")
        share = by_amt["flagged_amount"].sum() / max(r["flagged_amount"].sum(), 1)
        out.append(f"Flagged dollars are concentrated: 10 vendors hold {share:.0%} of them, led by "
                   f"{by_amt.iloc[0]['vendor']} ({money(by_amt.iloc[0]['flagged_amount'])}).")

    dup = e[e["test"] == "duplicate_exact"]
    if len(dup):
        out.append(f"{len(dup):,} payments repeat the same vendor, amount and date on a different payment "
                   f"document ({money(dup['amount'].abs().sum())}); most often for "
                   f"{dup['vendor'].value_counts().index[0]} ({dup['vendor'].value_counts().iloc[0]:,}).")
    inv = e[e["test"] == "duplicate_invoice"]
    if len(inv):
        out.append(f"{len(inv):,} payments reuse an invoice number already paid to the same vendor "
                   f"({money(inv['amount'].sum())}).")
    split = e[e["test"] == "split_payment"]
    if len(split):
        groups = split["group_key"].nunique()
        out.append(f"{groups:,} clusters of possible split payments ({len(split):,} payments) sit under the "
                   f"{result.config.approval_threshold:,.0f} approval limit but add up past it.")

    if result.benford_n:
        line = (f"Benford first-two-digit test on {result.benford_n:,} amounts: MAD "
                f"{result.benford_mad:.4f} ({result.benford_conformity}).")
        if not result.benford_spikes.empty:
            sp = result.benford_spikes.iloc[0]
            amount, _, times = sp["most_common_amounts"].split("), ")[0].partition(" (x")
            line += (f" The biggest spike is amounts starting '{sp['digits']}' ({sp['excess_count']:,} more "
                     f"than expected), led by {amount} paid {int(times.rstrip(')')):,} times.")
        out.append(line)

    if not result.name_variants.empty:
        nv = result.name_variants
        c1 = nv[nv["cluster_id"] == nv["cluster_id"].min()]
        out.append(f"{nv['cluster_id'].nunique():,} groups of near-identical vendor names, e.g. "
                   + " / ".join(f'"{v}"' for v in c1["vendor"].head(3)) + ".")

    wk = e[e["test"] == "weekend_holiday"]
    out.append(f"{len(wk):,} payments are dated on a weekend or US federal holiday."
               if len(wk) else "No payments are dated on a weekend or US federal holiday.")
    return out


def findings_markdown(result: AnalysisResult, title: str, notes: str = "") -> str:
    lines = [f"# {title}", ""]
    if notes:
        lines += [notes, ""]
    lines += ["## Headline findings", ""] + [f"- {f}" for f in headline_findings(result)] + [""]
    lines += ["## Data quality", "", "| Check | Status | Rows | Detail |", "|---|---|---:|---|"]
    for row in result.data_quality.to_dict(orient="records"):
        lines.append(f"| {row['check']} | {row['status']} | {row['count']:,} | {row['detail']} |")
    lines += ["", "## Exceptions by test", "", "| Test | Exceptions | Vendors | Amount |", "|---|---:|---:|---:|"]
    for row in test_summary(result).to_dict(orient="records"):
        amt = "" if pd.isna(row["amount"]) else money(row["amount"])
        lines.append(f"| {row['label']} | {row['exceptions']:,} | {row['vendors']:,} | {amt} |")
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
