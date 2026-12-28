import numpy as np
import pandas as pd

from paysift.mapping import parse_amount, parse_dates, standardize, suggest_mapping
from paysift.quality import find_coverage_window, run_quality_checks


def test_parse_amount_handles_accounting_formats():
    s = pd.Series(["$1,234.50", "(99.00)", "120.00 CR", "abc", " 7 ", None])
    out = parse_amount(s)
    assert out.iloc[:3].tolist() == [1234.5, -99.0, -120.0]
    assert np.isnan(out.iloc[3]) and out.iloc[4] == 7.0 and np.isnan(out.iloc[5])


def test_parse_dates_picks_format_and_flags_ambiguity():
    us = parse_dates(pd.Series(["03/21/2025", "12/31/2025"]))
    assert us.fmt == "%m/%d/%Y" and us.values.iloc[0] == pd.Timestamp("2025-03-21")
    ambiguous = parse_dates(pd.Series(["03/04/2025", "05/06/2025"]))
    assert ambiguous.ambiguous
    iso = parse_dates(pd.Series(["2025-01-03T00:00:00.000"]))
    assert iso.values.iloc[0] == pd.Timestamp("2025-01-03")


def test_suggest_mapping_on_unfamiliar_headers():
    df = pd.DataFrame({
        "Payee Name": ["Acme Inc", "Beta LLC"], "Paid Amount": ["$10.00", "$20.00"],
        "Check Date": ["2025-01-02", "2025-01-03"], "Invoice No": ["A1", "B2"], "Notes": ["x", "y"],
    })
    m = suggest_mapping(df).mapping
    assert m["vendor"] == "Payee Name" and m["amount"] == "Paid Amount" and m["date"] == "Check Date"
    assert m["invoice_number"] == "Invoice No"


def test_suggest_mapping_rejects_columns_whose_values_do_not_fit():
    df = pd.DataFrame({"amount": ["n/a", "unknown"], "vendor": ["A", "B"], "date": ["2025-01-01"] * 2})
    assert "amount" not in suggest_mapping(df).mapping


def test_standardize_reports_unparseable_values():
    df = pd.DataFrame({"v": ["A", None, "C"], "a": ["1", "x", "3"], "d": ["2025-01-01", "2025-01-02", "bad"]})
    std, rep = standardize(df, {"vendor": "v", "amount": "a", "date": "d"})
    assert rep.missing_vendor == 1 and rep.unparsed_amount == 1 and rep.unparsed_date == 1
    assert std["row_id"].tolist() == [1, 2, 3]


def test_coverage_window_drops_thin_months():
    dates = (["2024-01-15"] * 5 + ["2024-02-15"] * 5
             + [f"2024-{m:02d}-10" for m in range(3, 9) for _ in range(100)] + ["2024-09-01"] * 3)
    df = pd.DataFrame({"date": pd.to_datetime(dates)})
    w = find_coverage_window(df)
    assert w.start == pd.Timestamp("2024-03-01") and w.end == pd.Timestamp("2024-08-31")
    assert w.excluded_rows == 13


def test_coverage_window_keeps_a_quiet_month_but_not_a_long_gap():
    def window(quiet):
        months = pd.period_range("2023-01", periods=24, freq="M")
        dates = [m.to_timestamp() for i, m in enumerate(months) for _ in range(5 if i in quiet else 100)]
        return find_coverage_window(pd.DataFrame({"date": dates}))
    assert window([12]) is None or window([12]).excluded_rows == 0      # one slow January
    assert window(range(4, 10)).start == pd.Timestamp("2023-11-01")     # six thin months


def test_quality_warns_when_amount_is_repeated_on_every_line():
    raw = pd.DataFrame({"v": ["A"] * 6, "a": [100, 100, 100, 50, 50, 50],
                        "d": ["2025-01-01"] * 6, "p": ["P1", "P1", "P1", "P2", "P2", "P2"]})
    std, rep = standardize(raw, {"vendor": "v", "amount": "a", "date": "d", "payment_id": "p"})
    checks = {c.check: c for c in run_quality_checks(std, rep)}
    assert checks["Amount repeated on every line of a payment"].status == "warn"
