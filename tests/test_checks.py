"""Each audit test on tiny hand-made ledgers where the right answer is obvious."""

import pandas as pd

from paysift.checks import (
    duplicate_exact,
    duplicate_invoice,
    duplicate_near,
    just_below_threshold,
    negative_amount,
    new_vendor_large,
    round_amount,
    split_payment,
    vendor_outlier,
    weekend_holiday,
)
from paysift.config import AnalysisConfig
from tests.conftest import make_pay

CFG = AnalysisConfig()


def run(fn, rows, con_for, cfg=CFG):
    pay = make_pay(rows)
    return fn(con_for(pay), cfg, set(pay.columns))


def test_exact_duplicate_flags_second_document_only(con_for):
    rows = [
        {"vendor": "A", "amount": 500.0, "date": "2025-03-03", "payment_id": "P1"},
        {"vendor": "A", "amount": 500.0, "date": "2025-03-03", "payment_id": "P2"},  # duplicate
        {"vendor": "B", "amount": 80.0, "date": "2025-03-03", "payment_id": "Q1"},
        {"vendor": "B", "amount": 80.0, "date": "2025-03-03", "payment_id": "Q1"},   # same document: not a dup
    ]
    out = run(duplicate_exact, rows, con_for)
    assert out["row_id"].tolist() == [2]


def test_duplicate_invoice_matches_rekeyed_numbers(con_for):
    rows = [
        {"vendor": "A", "amount": 100.0, "date": "2025-01-02", "invoice_number": "ABC-01234"},
        {"vendor": "A", "amount": 100.0, "date": "2025-01-09", "invoice_number": "abc 1234"},
        {"vendor": "A", "amount": 100.0, "date": "2025-01-10", "invoice_number": "ABC-01235"},
        {"vendor": "B", "amount": 100.0, "date": "2025-01-10", "invoice_number": "ABC-01234"},  # other vendor
    ]
    out = run(duplicate_invoice, rows, con_for)
    assert out["row_id"].tolist() == [2]


def test_near_duplicate_ignores_recurring_amounts(con_for):
    rows = [
        {"vendor": "A", "amount": 2500.0, "date": "2025-01-02"},
        {"vendor": "A", "amount": 2500.0, "date": "2025-01-09"},   # flagged: 7 days later
        {"vendor": "A", "amount": 2500.0, "date": "2025-03-01"},   # 51 days later: outside window
    ] + [{"vendor": "RENT", "amount": 4000.0, "date": f"2025-{m:02d}-01"} for m in range(1, 7)]
    out = run(duplicate_near, rows, con_for)
    assert out["row_id"].tolist() == [2]


def test_split_payment_needs_similar_parts_unusual_for_vendor(con_for):
    rows = [
        {"vendor": "A", "amount": 6000.0, "date": "2025-05-05"},
        {"vendor": "A", "amount": 5800.0, "date": "2025-05-06"},   # 11,800 over the 10,000 limit
        {"vendor": "A", "amount": 120.0, "date": "2024-06-01"},     # long history keeps the rate low
        {"vendor": "B", "amount": 9000.0, "date": "2025-05-05"},
        {"vendor": "B", "amount": 2600.0, "date": "2025-05-06"},   # parts too different in size
    ]
    out = run(split_payment, rows, con_for)
    assert sorted(out["row_id"].tolist()) == [1, 2]


def test_split_payment_not_flagged_for_busy_vendor(con_for):
    days = pd.bdate_range("2025-01-01", "2025-03-31")
    rows = [{"vendor": "BUSY", "amount": 6000.0 + i, "date": d} for i, d in enumerate(days)]
    assert run(split_payment, rows, con_for).empty


def test_just_below_needs_a_repeated_pattern(con_for):
    rows = [
        {"vendor": "A", "amount": 9900.0, "date": "2025-01-02"},
        {"vendor": "A", "amount": 9750.0, "date": "2025-02-02"},
        {"vendor": "B", "amount": 9800.0, "date": "2025-01-02"},   # single: not flagged
    ]
    assert sorted(run(just_below_threshold, rows, con_for)["row_id"]) == [1, 2]


def test_vendor_outlier_uses_vendor_history(con_for):
    rows = [{"vendor": "A", "amount": 1000.0 + 10 * i, "date": "2025-01-02"} for i in range(20)]
    rows.append({"vendor": "A", "amount": 60_000.0, "date": "2025-02-02"})
    out = run(vendor_outlier, rows, con_for)
    assert out["row_id"].tolist() == [21]


def test_new_vendor_large_first_payment(con_for):
    rows = [{"vendor": f"V{i}", "amount": 100.0 + i, "date": "2025-01-02"} for i in range(40)]
    rows += [{"vendor": "NEW", "amount": 90_000.0, "date": "2025-06-02"},
             {"vendor": "NEW", "amount": 100.0, "date": "2025-06-09"}]
    out = run(new_vendor_large, rows, con_for)
    assert out["vendor"].tolist() == ["NEW"] and out["amount"].tolist() == [90_000.0]


def test_round_amount_and_weekend_holiday(con_for):
    rows = [
        {"vendor": "A", "amount": 25_000.0, "date": "2025-03-08"},   # round and a Saturday
        {"vendor": "A", "amount": 25_000.5, "date": "2025-12-25"},   # Christmas
        {"vendor": "A", "amount": 3_000.0, "date": "2025-03-10"},    # round but small
    ]
    assert run(round_amount, rows, con_for)["row_id"].tolist() == [1]
    wk = run(weekend_holiday, rows, con_for).set_index("row_id")["detail"]
    assert list(wk.index) == [1, 2] and "holiday" in wk[2]


def test_negative_amount_skips_reversals_and_netted_lines(con_for):
    rows = [
        {"vendor": "A", "amount": 700.0, "date": "2025-01-02", "payment_id": "P1"},
        {"vendor": "A", "amount": -700.0, "date": "2025-01-20", "payment_id": "P2"},  # reversal of row 1
        {"vendor": "B", "amount": 900.0, "date": "2025-01-02", "payment_id": "P3"},
        {"vendor": "B", "amount": -50.0, "date": "2025-01-02", "payment_id": "P3"},   # retainage line
        {"vendor": "C", "amount": -300.0, "date": "2025-01-02", "payment_id": "P4"},  # unmatched credit
    ]
    assert run(negative_amount, rows, con_for)["row_id"].tolist() == [5]
