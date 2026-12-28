import numpy as np
import pandas as pd
import pytest

from paysift.benford import benford_table, conformity, expected, leading_digits
from paysift.vendors import find_name_variants, normalize_vendor, payee_type


def test_normalize_vendor_removes_case_punctuation_and_suffixes():
    assert normalize_vendor("COMMONWEALTH. EDISON CO.") == "COMMONWEALTH EDISON"
    assert normalize_vendor("The Acme Company, Inc.") == "ACME"
    assert normalize_vendor("AT&T Corp") == "AT AND T"
    assert normalize_vendor("O'Hare Supply L L C") == "OHARE SUPPLY"
    assert normalize_vendor(None) is None


def _std(names_counts):
    rows = [{"vendor": normalize_vendor(n), "vendor_raw": n, "amount": 100.0}
            for n, c in names_counts for _ in range(c)]
    return pd.DataFrame(rows)


def test_name_variants_found_but_numbered_sites_and_initials_are_not():
    std = _std([("Lakeshore Recycling Systems", 5), ("Lakeshore Recycling System", 1),
                ("University of Illinois 04", 3), ("University of Illinois 05", 3),
                ("Smith, John A", 2), ("Smith, John B", 2)])
    nv = find_name_variants(std, 92)
    assert set(nv["vendor"]) == {"LAKESHORE RECYCLING SYSTEMS", "LAKESHORE RECYCLING SYSTEM"}


def test_benford_expected_and_leading_digits():
    assert abs(expected(1).sum() - 1) < 1e-12 and abs(expected(2).sum() - 1) < 1e-12
    ld = leading_digits(pd.Series([10, 99.99, 1234.5, 5, 0.5, 100]), 2)
    assert ld.tolist() == [10, 99, 12, 10]  # 5 and 0.5 are dropped


def test_benford_sample_conforms_and_uniform_does_not():
    rng = np.random.default_rng(0)
    benford_like = pd.Series(10 ** rng.uniform(1, 6, 20_000))  # log-uniform follows Benford
    _, mad, _ = benford_table(benford_like, 2)
    assert conformity(mad, 2) in ("Close conformity", "Acceptable conformity")
    uniform = pd.Series(rng.uniform(1000, 9999, 20_000))
    _, mad_u, _ = benford_table(uniform, 2)
    assert conformity(mad_u, 2) == "Nonconformity"


def test_site_codes_are_one_vendor_and_institutions_are_recognised():
    assert normalize_vendor("University of Chicago 03") == normalize_vendor("University of Chicago")
    assert payee_type("MUNICIPAL EMPLOYEE PENSION FD") == "Institution"
    assert payee_type("GREATER CHICAGO FOOD BANK") == payee_type("ACME PAVING") == "Vendor"


@pytest.mark.parametrize("name, kind", [
    ("Miscellaneous Vendor", "Placeholder"), ("ONE TIME PAY VENDOR - P-CARD", "Placeholder"),
    ("Z_Supplier Redacted by Finance", "Placeholder"), ("Social Services Provider", "Placeholder"),
    ("Miscellaneous Janitorial Services", "Vendor"), ("Provider Partners", "Vendor"),
])
def test_catch_all_names_are_placeholders(name, kind):
    assert payee_type(normalize_vendor(name)) == kind
