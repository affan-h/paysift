"""Each audit test on tiny hand-made ledgers where the right answer is obvious."""

import pandas as pd
import pytest

from paysift.checks import (
    connect,
    duplicate_exact,
    duplicate_invoice,
    duplicate_lookalike,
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


def test_exact_duplicate_flags_the_second_payment_but_not_standing_prices(run):
    rows = [
        {"vendor": "A", "amount": 500.0, "date": "2025-03-03"},
        {"vendor": "A", "amount": 500.0, "date": "2025-03-03"},  # duplicate
        {"vendor": "B", "amount": 500.0, "date": "2025-03-03"},  # other vendor
    ] + [{"vendor": "DAY RATE", "amount": 80.0, "date": f"2025-03-{d:02d}"} for d in (3, 3, 4, 5, 6)]
    assert run(duplicate_exact, rows, CFG)["row_id"].tolist() == [2]


def test_duplicate_invoice_matches_rekeyed_numbers(run):
    rows = [
        {"vendor": "A", "amount": 100.0, "date": "2025-01-02", "invoice_number": "ABC-01234"},
        {"vendor": "A", "amount": 100.0, "date": "2025-01-09", "invoice_number": "abc 1234"},
        {"vendor": "A", "amount": 100.0, "date": "2025-01-10", "invoice_number": "ABC-01235"},
        {"vendor": "B", "amount": 100.0, "date": "2025-01-10", "invoice_number": "ABC-01234"},  # other vendor
    ]
    out = run(duplicate_invoice, rows, CFG)
    assert out["row_id"].tolist() == [2]


@pytest.mark.parametrize("first, second, amount, flagged", [
    ("437611", "437611-REP", 100.0, True),     # letters added to a number that was already paid
    ("437611-REP", "437611", 100.0, True),
    ("2025JAN", "2025FEB", 100.0, False),      # two different bills
    ("437611", "437611", 60.0, False),         # part-payments: the amounts are far apart
    ("437611", "437611", 98.0, True),          # nearly the same amount
])
def test_duplicate_invoice_suffixes_and_amounts(run, first, second, amount, flagged):
    rows = [{"vendor": "A", "amount": 100.0, "date": "2025-01-02", "invoice_number": first},
            {"vendor": "A", "amount": amount, "date": "2025-01-20", "invoice_number": second}]
    assert run(duplicate_invoice, rows, CFG)["row_id"].tolist() == ([2] if flagged else [])


def test_near_duplicate_finds_an_invoice_inside_a_bigger_check():
    pay = make_pay([{"vendor": "A", "amount": 512.76, "date": "2025-01-02"},
                    {"vendor": "A", "amount": 5940.41, "date": "2025-01-09"}])
    lines = pd.DataFrame([("A", 1, 512.76, "M26691"), ("A", 2, 512.76, "M26991"), ("A", 2, 5427.65, "M27000")],
                         columns=["vendor", "payment_row", "amount", "invoice_number"])
    lines["date"] = lines["payment_row"].map(pay.set_index("row_id")["date"])
    con = connect(pay, lines)
    assert duplicate_near(con, CFG)[["row_id", "amount"]].values.tolist() == [[2, 512.76]]
    con.close()


def test_near_duplicate_covers_small_payments(run):
    rows = [{"vendor": v, "amount": a, "date": d} for v, a in [("A", 740.0), ("B", 40.0)]
            for d in ("2025-01-02", "2025-01-09")]
    assert run(duplicate_near, rows, CFG)["vendor"].tolist() == ["A"]


def test_near_duplicate_ignores_recurring_amounts(run):
    rows = [
        {"vendor": "A", "amount": 2500.0, "date": "2025-01-02"},
        {"vendor": "A", "amount": 2500.0, "date": "2025-01-23"},   # flagged: 21 days later
        {"vendor": "B", "amount": 2500.0, "date": "2025-01-02"},
        {"vendor": "B", "amount": 2500.0, "date": "2025-03-01"},   # 58 days later: outside the window
    ] + [{"vendor": "RENT", "amount": 4000.0, "date": f"2025-{m:02d}-01"} for m in range(1, 7)]
    assert run(duplicate_near, rows, CFG)["row_id"].tolist() == [2]


def test_one_bill_paid_to_two_records_of_a_vendor():
    rows = [
        {"vendor": "ACME SUPPLY", "amount": 4321.0, "date": "2025-01-02"},
        {"vendor": "ACME SUPLY", "amount": 4321.0, "date": "2025-01-10"},   # flagged
        {"vendor": "OTHER", "amount": 4321.0, "date": "2025-01-10"},        # a different vendor
    ]
    alike = pd.DataFrame({"vendor": ["ACME SUPPLY", "ACME SUPLY"], "cluster_id": [1, 1]})
    flags = duplicate_lookalike(connect(make_pay(rows), alike=alike), CFG)
    assert flags["row_id"].tolist() == [2]


SPLIT = [
    {"vendor": "A", "amount": 6000.0, "date": "2025-05-05"},
    {"vendor": "A", "amount": 5800.0, "date": "2025-05-06"},   # 11,800 together, over the 10,000 limit
    {"vendor": "C", "amount": 120.0, "date": "2025-01-01"},
    {"vendor": "B", "amount": 9000.0, "date": "2025-05-05"},
    {"vendor": "B", "amount": 2600.0, "date": "2025-06-06"},   # a month apart
]


def test_split_payment_flags_an_unusual_group(run):
    assert sorted(run(split_payment, SPLIT, CFG)["row_id"]) == [1, 2]


def test_payments_under_a_contract_are_not_splits(run):
    assert run(split_payment, [{**r, "contract": "C-1"} for r in SPLIT], CFG).empty


def test_split_payment_not_flagged_for_busy_vendor(run):
    days = pd.bdate_range("2025-01-01", "2025-03-31")
    rows = [{"vendor": "BUSY", "amount": 6000.0 + i, "date": d} for i, d in enumerate(days)]
    assert run(split_payment, rows, CFG).empty


def test_just_below_needs_a_repeated_pattern(run):
    rows = [
        {"vendor": "A", "amount": 9900.0, "date": "2025-01-02"},
        {"vendor": "A", "amount": 9750.0, "date": "2025-02-02"},
        {"vendor": "B", "amount": 9800.0, "date": "2025-01-02"},   # single: not flagged
    ]
    assert sorted(run(just_below_threshold, rows, CFG)["row_id"]) == [1, 2]


def test_vendor_outlier_uses_vendor_history(run):
    rows = [{"vendor": "A", "amount": 1000.0 + 10 * i, "date": "2025-01-02"} for i in range(20)]
    rows.append({"vendor": "A", "amount": 60_000.0, "date": "2025-02-02"})
    out = run(vendor_outlier, rows, CFG)
    assert out["row_id"].tolist() == [21]


def test_new_vendor_large_first_payment(run):
    rows = [{"vendor": f"V{i}", "amount": 100.0 + i, "date": "2025-01-02"} for i in range(40)]
    rows += [{"vendor": "NEW", "amount": 90_000.0, "date": "2025-06-02"},
             {"vendor": "NEW", "amount": 100.0, "date": "2025-06-09"}]
    out = run(new_vendor_large, rows, CFG)
    assert out["vendor"].tolist() == ["NEW"] and out["amount"].tolist() == [90_000.0]


def test_round_amount_and_weekend_holiday(run):
    rows = [
        {"vendor": "A", "amount": 25_000.0, "date": "2025-03-08"},   # round and a Saturday
        {"vendor": "A", "amount": 25_000.5, "date": "2025-12-25"},   # Christmas
        {"vendor": "A", "amount": 3_000.0, "date": "2025-03-10"},    # round but small
    ] + [{"vendor": f"V{i}", "amount": 100.5, "date": d}             # normal days have several payments
         for d in ("2025-03-10", "2025-03-11", "2025-03-12") for i in range(5)]
    assert run(round_amount, rows, CFG)["row_id"].tolist() == [1]
    wk = run(weekend_holiday, rows, CFG).set_index("row_id")["detail"]
    assert list(wk.index) == [1, 2] and "holiday" in wk[2]


def test_normal_payment_run_on_a_holiday_is_ignored(run):
    rows = [{"vendor": f"V{i}", "amount": 100.0 + i, "date": d}
            for d in ("2025-11-10", "2025-11-11", "2025-11-12") for i in range(10)]  # Veterans Day, as busy as usual
    rows.append({"vendor": "A", "amount": 50.0, "date": "2025-11-15"})  # one payment on a Saturday
    assert run(weekend_holiday, rows, CFG)["vendor"].tolist() == ["A"]


def test_new_vendor_uses_history_before_the_analysis_window(run):
    rows = [{"vendor": f"V{i}", "amount": 100.0 + i, "date": "2025-01-02"} for i in range(40)]
    rows.append({"vendor": "OLD", "amount": 90_000.0, "date": "2025-06-02", "first_seen": pd.Timestamp("2023-01-01")})
    for r in rows:
        r.setdefault("first_seen", pd.Timestamp(r["date"]))
    assert run(new_vendor_large, rows, CFG).empty


def test_unmatched_credit_skips_reversals(run):
    rows = [
        {"vendor": "A", "amount": 700.0, "date": "2025-01-02"},
        {"vendor": "A", "amount": -700.0, "date": "2025-01-20"},  # reversal of row 1
        {"vendor": "C", "amount": -300.0, "date": "2025-01-02"},  # unmatched credit
    ]
    assert run(negative_amount, rows, CFG)["row_id"].tolist() == [3]


@pytest.mark.parametrize("test, flagged", [(round_amount, 0), (duplicate_exact, 1)])
def test_institutions_only_get_duplicate_style_tests(run, test, flagged):
    rows = [{"vendor": "PENSION FUND", "amount": 99_000_000.0, "date": "2025-01-02", "payee_type": "Institution"}] * 2
    assert len(run(test, rows, CFG)) == flagged
