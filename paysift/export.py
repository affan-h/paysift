"""Excel workbook for auditors.

Auditors work in Excel, so the export is built to be worked in, not just
read: every exception and vendor row has Reviewer / Status / Notes columns
with a status dropdown, filters and frozen headers are on, and a Methodology
sheet explains each test and the score so the workpaper stands on its own.
"""

from __future__ import annotations

import io
from datetime import datetime

import pandas as pd

from paysift.checks import TEST_LABELS, TEST_RATIONALE
from paysift.config import MAIN_POINTS, MAIN_TESTS, SUPPORTING_POINTS, AnalysisConfig
from paysift.insights import headline_findings, test_summary
from paysift.pipeline import AnalysisResult
from paysift.scoring import review_list

STATUSES = ["Not started", "In review", "Explained - no issue", "Escalated", "Closed"]
REVIEW_COLS = ["Reviewer", "Status", "Review notes"]

TEST_SETTINGS = {
    "duplicate_exact": lambda c: f"Ignores amounts paid on {c.standing_price_days}+ different days",
    "duplicate_invoice": lambda c: "Ignores case, punctuation, leading zeros and an INV prefix",
    "duplicate_near": lambda c: f"Within {c.near_duplicate_days} days; {c.materiality:,.0f} or more; ignores amounts "
                                f"paid on {c.standing_price_days}+ different days",
    "duplicate_lookalike": lambda c: f"Vendor names {c.name_similarity:.0f}+ out of 100 alike; within "
                                     f"{c.near_duplicate_days} days; {c.materiality:,.0f} or more",
    "split_payment": lambda c: f"Limit {c.approval_threshold:,.0f}; within {c.split_window_days} days; under "
                               f"{c.split_max_probability:.1%} likely at the vendor's normal pace; not under a contract",
    "vendor_outlier": lambda c: f"Modified z-score over {c.outlier_z}; {c.outlier_min_history}+ payments; "
                                f"{c.materiality:,.0f} or more",
    "just_below_threshold": lambda c: f"Within {c.just_below_band:.0%} under {c.approval_threshold:,.0f}; "
                                      f"{c.just_below_min_count}+ per vendor; not under a contract",
    "new_vendor_large": lambda c: f"Top {1 - c.new_vendor_percentile:.0%} of payments; not in the first "
                                  f"{c.new_vendor_grace_days} days",
    "round_amount": lambda c: f"Multiple of {c.round_amount_unit:,.0f}; {c.round_amount_min:,.0f} or more",
    "weekend_holiday": lambda c: f"Ignores days at least {c.normal_day_share:.0%} as busy as a typical day",
    "negative_amount": lambda c: "No payment of the same amount in the previous 90 days",
    "name_variant": lambda c: f"Similarity {c.name_similarity:.0f} out of 100 or more; same digits",
}


def methodology_frame(cfg: AnalysisConfig) -> pd.DataFrame:
    return pd.DataFrame([
        {"Test": TEST_LABELS[t], "Type": "Main" if t in MAIN_TESTS else "Supporting",
         "Points": MAIN_POINTS if t in MAIN_TESTS else SUPPORTING_POINTS,
         "Why it matters": TEST_RATIONALE[t], "Settings used": TEST_SETTINGS[t](cfg)}
        for t in TEST_LABELS
    ])


def _write_table(writer, df: pd.DataFrame, sheet: str, fmts: dict, widths: dict | None = None,
                 review: bool = False, start_row: int = 0) -> None:
    df = df.copy()
    if review:
        for c in REVIEW_COLS:
            df[c] = ""
        df["Status"] = STATUSES[0]
    df.to_excel(writer, sheet_name=sheet, index=False, startrow=start_row)
    ws = writer.sheets[sheet]
    wb = writer.book
    header = wb.add_format({"bold": True, "bg_color": "#1F3A5F", "font_color": "white", "text_wrap": True,
                            "valign": "top", "border": 1})
    for i, col in enumerate(df.columns):
        ws.write(start_row, i, col, header)
        width = (widths or {}).get(col, min(max(len(str(col)) + 2, 12), 40))
        ws.set_column(i, i, width, fmts.get(col))
    n = len(df)
    if n:
        ws.autofilter(start_row, 0, start_row + n, len(df.columns) - 1)
    ws.freeze_panes(start_row + 1, 1)
    if review and n:
        s = df.columns.get_loc("Status")
        ws.data_validation(start_row + 1, s, start_row + n, s, {"validate": "list", "source": STATUSES})


def build_workbook(result: AnalysisResult, title: str = "PaySift review") -> bytes:
    buf = io.BytesIO()
    cfg = result.config
    with pd.ExcelWriter(buf, engine="xlsxwriter", datetime_format="yyyy-mm-dd", date_format="yyyy-mm-dd") as w:
        wb = w.book
        money = wb.add_format({"num_format": "#,##0.00"})
        wrap = wb.add_format({"text_wrap": True, "valign": "top"})
        bold = wb.add_format({"bold": True})
        h1 = wb.add_format({"bold": True, "font_size": 16, "font_color": "#1F3A5F"})
        note = wb.add_format({"italic": True, "font_color": "#7A4B00", "text_wrap": True})

        # ---- Summary
        ws = wb.add_worksheet("Summary")
        w.sheets["Summary"] = ws
        ws.set_column(0, 0, 34)
        ws.set_column(1, 1, 110, wrap)
        ws.write(0, 0, title, h1)
        ws.write(1, 0, f"Generated {datetime.now():%Y-%m-%d %H:%M} by PaySift")
        ws.merge_range(2, 0, 2, 1, "Every flagged item is an exception for review: a reason to look, "
                       "not a finding of fraud or error.", note)
        s = result.summary
        facts = [
            ("Rows in file", f"{s['rows_in_file']:,}"),
            ("Payments analysed", f"{s['payments_analysed']:,} (from {s['lines_analysed']:,} lines)"),
            ("Period", f"{s['start']:%Y-%m-%d} to {s['end']:%Y-%m-%d}"),
            ("Vendors", f"{s['vendors']:,}"),
            ("Total paid", f"{s['total_paid']:,.2f}"),
            ("Payments to review", f"{s['payments_flagged']:,} ({s['pct_payments_flagged']}%)"),
            ("Amount to review: vendors", f"{s['amount_flagged'] - s['amount_flagged_institutions']:,.2f}"),
            ("Amount to review: institutions", f"{s['amount_flagged_institutions']:,.2f}"),
            ("Vendors flagged / High priority", f"{s['vendors_flagged']:,} / {s['high_priority_vendors']:,}"),
            ("Approval limit used", f"{cfg.approval_threshold:,.0f} (set this to your organisation's limit)"),
        ]
        r = 4
        for k, v in facts:
            ws.write(r, 0, k, bold)
            ws.write(r, 1, v)
            r += 1
        r += 1
        ws.write(r, 0, "Headline findings", bold)
        for f in headline_findings(result):
            ws.write(r, 1, f)
            r += 1
        r += 1
        ws.write(r, 0, "Column mapping used", bold)
        for field, col in result.mapping.items():
            ws.write(r, 1, f"{field} <- {col}")
            r += 1
        r += 1
        ws.write(r, 0, "Sheets", bold)
        for name, desc in [
            ("Payments to Review", "Each payment on the review list once, most signals first, with review columns"),
            ("Vendor Ranking", "Vendors ordered by risk score, with review columns"),
            ("Exceptions", "Every flagged payment with the reason, filterable by test"),
            ("Score Breakdown", "How each vendor's score was built, test by test"),
            ("Tests Summary", "Exceptions, vendors and dollars per test"),
            ("Data Quality", "Checks run before analysis"),
            ("Name Variants", "Groups of near-identical vendor names"),
            ("Benford", "First-two-digit distribution vs Benford's Law, with chart"),
            ("Methodology", "What each test does, settings used and points"),
        ]:
            ws.write(r, 1, f"{name}: {desc}")
            r += 1

        # ---- Payments to review
        pr = review_list(result.exceptions).rename(columns={
            "row_id": "Source row", "vendor": "Vendor", "date": "Date", "amount": "Amount", "points": "Points",
            "tests": "Tests", "why": "Why flagged"})
        _write_table(w, pr, "Payments to Review", {"Amount": money, "Why flagged": wrap, "Tests": wrap},
                     {"Vendor": 36, "Tests": 45, "Why flagged": 70, "Review notes": 40}, review=True)

        # ---- Vendor ranking
        vr = result.vendor_ranking.rename(columns={
            "rank": "Rank", "vendor": "Vendor", "payee_type": "Payee type", "risk_score": "Risk score",
            "priority": "Priority", "tests_triggered": "Tests triggered", "reasons": "Reasons (flags)",
            "flagged_payments": "Payments to review", "flagged_amount": "Amount to review", "payments": "Payments",
            "total_paid": "Total paid", "raw_names": "Names as recorded"})
        _write_table(w, vr, "Vendor Ranking",
                     {"Amount to review": money, "Total paid": money, "Reasons (flags)": wrap},
                     {"Vendor": 38, "Reasons (flags)": 70, "Names as recorded": 40, "Review notes": 40}, review=True)
        ws = w.sheets["Vendor Ranking"]
        if len(vr):
            pcol = vr.columns.get_loc("Priority")
            for label, color in [("High", "#F8CBAD"), ("Medium", "#FFE699"), ("Low", "#E2EFDA")]:
                ws.conditional_format(1, pcol, len(vr), pcol, {"type": "cell", "criteria": "==",
                                                              "value": f'"{label}"',
                                                              "format": wb.add_format({"bg_color": color})})
            scol = vr.columns.get_loc("Risk score")
            ws.conditional_format(1, scol, len(vr), scol, {"type": "data_bar", "bar_color": "#5B8DB8"})

        # ---- Exceptions with payment details
        exc = result.exceptions.copy()
        details = [c for c in ["row_id", "vendor_raw", "payment_id", "invoice_number", "department",
                               "contract", "reference", "payment_method", "description"] if c in result.payments.columns]
        exc = exc.merge(result.payments[details], on="row_id", how="left")
        exc.insert(1, "Test", exc["test"].map(TEST_LABELS))
        exc.insert(2, "Type", ["Main" if t in MAIN_TESTS else "Supporting" for t in exc["test"]])
        rank = result.vendor_ranking.set_index("vendor")["rank"]
        exc.insert(0, "Vendor rank", exc["vendor"].map(rank).astype("Int64"))
        exc = exc.drop(columns="test").sort_values(["Vendor rank", "Test", "date"])
        exc = exc.rename(columns={"vendor": "Vendor", "row_id": "Source row", "date": "Date", "amount": "Amount",
                                  "group_key": "Group", "detail": "Why flagged", "vendor_raw": "Vendor as recorded",
                                  "payment_id": "Payment ID", "invoice_number": "Invoice", "department": "Department",
                                  "contract": "Contract", "reference": "Reference",
                                  "payment_method": "Method",
                                  "description": "Description"})
        _write_table(w, exc, "Exceptions", {"Amount": money, "Why flagged": wrap},
                     {"Vendor": 32, "Test": 34, "Why flagged": 60, "Vendor as recorded": 32, "Review notes": 40},
                     review=True)

        # ---- Score breakdown
        bd = result.score_breakdown.drop(columns="test").rename(columns={
            "vendor": "Vendor", "test_label": "Test", "hits": "Flags", "above_average": "Above average rate",
            "points": "Points"})
        _write_table(w, bd, "Score Breakdown", {}, {"Vendor": 38, "Test": 50})

        ts = test_summary(result).drop(columns="test").rename(columns={
            "label": "Test", "type": "Type", "exceptions": "Flags", "vendors": "Vendors", "amount": "Amount"})
        _write_table(w, ts, "Tests Summary", {"Amount": money}, {"Test": 55})

        dq = result.data_quality.rename(columns={"check": "Check", "status": "Status", "count": "Rows",
                                                 "pct": "% of rows", "detail": "Detail"})
        _write_table(w, dq, "Data Quality", {"Detail": wrap}, {"Check": 50, "Detail": 100})

        nv = result.name_variants.rename(columns={
            "cluster_id": "Group", "vendor": "Vendor (cleaned)", "payments": "Payments", "total": "Total paid",
            "raw_names": "Names as recorded", "best_match_score": "Similarity"})
        _write_table(w, nv, "Name Variants", {"Total paid": money}, {"Vendor (cleaned)": 40, "Names as recorded": 50},
                     review=True)

        # ---- Benford with a native Excel chart
        bt = result.benford_digits
        if not bt.empty:
            b = bt.rename(columns={"digits": "First two digits", "count": "Count", "observed": "Observed",
                                   "expected": "Benford expected", "z": "z", "excess_count": "Excess count"})
            ws_name = "Benford"
            _write_table(w, b, ws_name, {"Observed": wb.add_format({"num_format": "0.00%"}),
                                         "Benford expected": wb.add_format({"num_format": "0.00%"})},
                         start_row=3)
            ws = w.sheets[ws_name]
            ws.write(0, 0, f"MAD {result.benford_mad:.4f}: {result.benford_conformity} "
                           f"(Nigrini first-two-digit cut-offs 0.0012 / 0.0018 / 0.0022)", bold)
            ws.write(1, 0, f"{result.benford_n:,} amounts of 10 or more")
            n = len(b)
            chart = wb.add_chart({"type": "column"})
            chart.add_series({"name": "Observed", "categories": [ws_name, 4, 0, 3 + n, 0],
                              "values": [ws_name, 4, 2, 3 + n, 2], "fill": {"color": "#5B8DB8"}, "gap": 30})
            line = wb.add_chart({"type": "line"})
            line.add_series({"name": "Benford expected", "categories": [ws_name, 4, 0, 3 + n, 0],
                             "values": [ws_name, 4, 3, 3 + n, 3], "line": {"color": "#C0504D", "width": 2}})
            chart.combine(line)
            chart.set_title({"name": "First two digits: observed vs Benford"})
            chart.set_y_axis({"num_format": "0%"})
            chart.set_size({"width": 900, "height": 380})
            chart.set_legend({"position": "top"})
            ws.insert_chart("H4", chart)
            if not result.benford_spikes.empty:
                sp = result.benford_spikes.rename(columns={
                    "digits": "Digits", "count": "Count", "excess_count": "Excess", "z": "z",
                    "most_common_amounts": "Most common amounts"})
                sp.to_excel(w, sheet_name=ws_name, index=False, startrow=25, startcol=7)
                ws.write(24, 7, "Most over-represented digit pairs and the amounts behind them", bold)

        _write_table(w, methodology_frame(cfg), "Methodology", {"Why it matters": wrap, "Settings used": wrap},
                     {"Test": 40, "Why it matters": 80, "Settings used": 50})
        ws = w.sheets["Methodology"]
        r = len(TEST_LABELS) + 3
        for line_ in [
            f"Risk score = {MAIN_POINTS} points per main test + {SUPPORTING_POINTS} per supporting test.",
            "A test only earns points if the vendor is flagged more often than average for its number of payments.",
            "Priority: High = 4 or more, Medium = 2 or 3, Low = 0 or 1. Ties are ordered by amount to review.",
            "A payment is on the review list if at least one main test flags it. Payments get points the same way.",
            "Only duplicate, weekend and name tests apply to institutions (pension funds, banks, public bodies).",
            "Vendor names are compared after removing case, punctuation and legal suffixes (Inc, LLC, Co...).",
        ]:
            ws.write(r, 0, line_)
            r += 1
    return buf.getvalue()
