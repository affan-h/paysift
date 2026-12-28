"""Lines of one payment must be added up before anything is tested."""

import pandas as pd

from paysift import AnalysisConfig, run_analysis
from paysift.checks import connect, duplicate_invoice
from paysift.payments import combine_lines

MAPPING = {c: c for c in ("vendor", "amount", "date", "payment_id", "invoice_number")}


def _raw(rows):
    return pd.DataFrame(rows, columns=["vendor", "amount", "date", "payment_id", "invoice_number"]).astype(str)


def _run(rows):
    return run_analysis(_raw(rows), MAPPING, restrict_to_coverage=False, today=pd.Timestamp("2026-01-01"))


def test_lines_with_the_same_number_vendor_and_date_are_one_payment():
    r = _run([("Acme", 6000, "2025-03-03", "P1", "A1"), ("Acme", 6000, "2025-03-03", "P1", "A2"),
              ("Acme", 50, "2025-03-04", "P1", "A3"),    # number reused on another day
              ("Beta", 70, "2025-03-03", "P1", "B1")])   # number reused for another vendor
    assert sorted(r.payments["amount"]) == [50, 70, 12000]
    assert r.summary["lines_analysed"] == 4
    assert r.exceptions[r.exceptions["test"].isin(["split_payment", "duplicate_exact"])].empty


def test_without_a_payment_number_every_row_is_a_payment():
    lines = pd.DataFrame({"row_id": [1, 2], "vendor": ["A", "A"], "amount": [5.0, 5.0],
                          "date": pd.to_datetime(["2025-01-02"] * 2)})
    assert len(combine_lines(lines)[0]) == 2


def test_invoice_is_a_duplicate_only_across_payments():
    r = _run([("Acme", 60, "2025-03-03", "P1", "INV-0042"), ("Acme", 40, "2025-03-03", "P1", "INV-0042"),
              ("Acme", 100, "2025-05-05", "P2", "42")])
    flags = r.exceptions[r.exceptions["test"] == "duplicate_invoice"]
    assert flags["row_id"].tolist() == [3] and flags["amount"].tolist() == [100]


def test_invoice_test_is_skipped_without_invoice_numbers():
    pay = pd.DataFrame({"row_id": [1], "vendor": ["A"], "amount": [1.0], "date": pd.to_datetime(["2025-01-02"])})
    assert duplicate_invoice(connect(pay), AnalysisConfig()).empty
