"""End to end: made-up data, scoring, saving, Excel and the API."""

import io

import openpyxl
import pandas as pd
import pytest
from fastapi.testclient import TestClient

from api.main import app
from paysift import run_analysis
from paysift.config import MAIN_TESTS
from paysift.demo import DATASETS
from paysift.export import build_workbook
from paysift.files import read_table
from paysift.scoring import priority, review_list, score_vendors
from paysift.synthetic import generate
from paysift.validation import compare_rankings, counts_per_test, review_list_counts

API = TestClient(app)


@pytest.fixture(scope="module")
def ledger():
    df, planted = generate(seed=7, n_vendors=150)
    result = run_analysis(df.drop(columns="anomaly"), DATASETS["synthetic"].mapping, restrict_to_coverage=False,
                          today=pd.Timestamp("2026-01-01"))
    labels = pd.Series(df["anomaly"].to_numpy(), index=range(1, len(df) + 1)).loc[result.payments["row_id"]]
    return df, planted, result, labels


def test_generator_is_repeatable():
    a, b = generate(seed=3, n_vendors=60)[0], generate(seed=3, n_vendors=60)[0]
    pd.testing.assert_frame_equal(a, b)


def test_every_test_beats_picking_payments_at_random(ledger):
    _, _, result, labels = ledger
    t = counts_per_test(result, labels, ledger[1]).drop(index="name_variant")
    assert (t["correct"] / t["flagged"] > t["planted"] / len(labels)).all()
    assert (t["correct"] > 0).all()


def test_review_list_and_ranking_beat_chance(ledger):
    _, planted, result, labels = ledger
    review = review_list_counts(result, labels)
    assert review["several_correct"] / review["several"] > 0.7
    assert review["correct"] / review["flagged"] > 10 * (labels != "").mean()
    rankings, facts = compare_rankings(result, planted)
    assert rankings["PaySift score"]["auc"] > rankings["Total paid"]["auc"]
    assert facts["high_correct"] / facts["high"] > facts["problem_vendors"] / facts["vendors"]


def test_score_is_the_sum_of_its_breakdown(ledger):
    result = ledger[2]
    points = result.score_breakdown.groupby("vendor")["points"].sum()
    r = result.vendor_ranking.set_index("vendor")
    assert (r["risk_score"] == points.reindex(r.index)).all()
    assert [priority(s) for s in (4, 3, 2, 1, 0)] == ["High", "Medium", "Medium", "Low", "Low"]


def test_a_test_only_scores_when_a_vendor_is_flagged_more_than_average():
    payments = pd.DataFrame({"vendor": ["BUSY"] * 98 + ["SMALL"] * 2, "vendor_raw": "x", "payee_type": "Vendor",
                             "amount": 10.0})
    flags = pd.DataFrame({"test": "duplicate_exact", "vendor": ["BUSY", "SMALL"], "row_id": [1, 99], "amount": 10.0,
                          "date": pd.Timestamp("2025-01-02"), "detail": "x"})
    ranking, _ = score_vendors(flags, payments)
    assert ranking.set_index("vendor")["risk_score"].to_dict() == {"SMALL": 2, "BUSY": 0}


def test_flagged_money_is_part_of_what_was_paid(ledger):
    result = ledger[2]
    flagged = review_list(result.exceptions)
    main = result.exceptions[result.exceptions["test"].isin(MAIN_TESTS)]
    assert flagged["row_id"].is_unique and set(flagged["row_id"]) == set(main["row_id"])
    assert flagged["points"].is_monotonic_decreasing and flagged["points"].min() == 2
    assert (flagged["amount"] > 0).all()
    assert result.summary["amount_flagged"] <= result.payments["amount"].clip(lower=0).sum()


def test_cancelled_and_catch_all_payments_are_not_tested():
    raw = pd.DataFrame([
        ("ACME", 900, "2025-01-02", "1", "Cancelled"), ("ACME", 900, "2025-01-09", "2", "Cleared"),   # reissued check
        ("BOLT", 900, "2025-01-02", "3", "Cleared"), ("BOLT", 900, "2025-01-09", "4", "Cleared"),     # paid twice
        ("Miscellaneous Vendor", 900, "2025-01-02", "5", "Cleared"),
        ("Miscellaneous Vendor", 900, "2025-01-09", "6", "Cleared"),
    ], columns=["vendor", "amount", "date", "payment_id", "status"])
    result = run_analysis(raw, {c: c for c in raw}, restrict_to_coverage=False)
    near = result.exceptions[result.exceptions["test"] == "duplicate_near"]
    assert near["vendor"].tolist() == ["BOLT"]
    assert result.summary["payments_analysed"] == 5 and result.summary["placeholder_payments"] == 2


def test_a_run_reports_every_step_and_always_gives_the_same_result():
    """One check with several repeated invoices must show the same amount every time: the largest."""
    rows = [("ACME", amount, day, check, f"A-{amount}") for check, day in (("1", "2025-01-02"), ("2", "2025-03-03"))
            for amount in range(300, 340)]
    raw = pd.DataFrame(rows, columns=["vendor", "amount", "date", "payment_id", "invoice_number"]).astype(str)
    steps = []
    runs = [run_analysis(raw, {c: c for c in raw}, restrict_to_coverage=False, step=lambda *s: steps.append(s))
            for _ in range(3)]
    for again in runs[1:]:
        pd.testing.assert_frame_equal(runs[0].exceptions, again.exceptions)
    assert review_list(runs[0].exceptions)["amount"].tolist() == [339]
    finished = [s[0] for s in steps if len(s) == 2]
    assert len(finished) == 3 * 17 and [s[0] for s in steps if len(s) == 1] == finished


def test_excel_export(ledger):
    result = ledger[2]
    wb = openpyxl.load_workbook(io.BytesIO(build_workbook(result, "test")))
    assert {"Summary", "Payments to Review", "Vendor Ranking", "Exceptions", "Methodology", "Benford"} <= set(wb.sheetnames)
    assert {"Reviewer", "Status", "Review notes", "Why flagged"} <= {c.value for c in wb["Exceptions"][1]}
    assert wb["Exceptions"].max_row == len(result.exceptions) + 1


def test_read_table_handles_common_exports():
    assert read_table("a.csv", "Payee;Paid\nCafé;1,5\n".encode("latin-1")).iloc[0].tolist() == ["Café", "1,5"]
    assert read_table("a.csv", b"id,v\n00042,x\n")["id"].tolist() == ["00042"]
    for name, data in [("a.csv", b""), ("a.xlsx", b"not excel")]:
        with pytest.raises(ValueError):
            read_table(name, data)


def _post(csv: bytes, mapping: str | None = None):
    return API.post("/analyze?restrict_to_coverage=false", files={"file": ("p.csv", csv, "text/csv")},
                    data={"mapping": mapping} if mapping else None)


def test_api_analyses_a_file(ledger):
    csv = ledger[0].drop(columns="anomaly").head(3000).to_csv(index=False, sep=";").encode()
    body = _post(csv)
    assert body.status_code == 200, body.text
    assert body.json()["summary"]["lines_analysed"] == 3000
    assert body.json()["mapping"]["vendor"] == "vendor_name"


@pytest.mark.parametrize("mapping, status, message", [
    ("not json", 400, "must be JSON"), ("[]", 422, "must be an object"), ('{"vendor": 5}', 422, "must be an object"),
    ('{"vendor": "nope", "amount": "a", "date": "d"}', 422, "not in the file"),
    ('{"vendor": "v", "amount": "v", "date": "d"}', 422, "No usable payments were found"),
])
def test_api_explains_bad_input_instead_of_crashing(mapping, status, message):
    response = _post(b"v,a,d\nAcme Inc,10,2025-01-02\n", mapping)
    assert response.status_code == status and message in response.text
