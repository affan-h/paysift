"""End to end: synthetic data, scoring, export, AI guard and API."""

import io

import numpy as np
import openpyxl
import pandas as pd
import pytest

from paysift import AnalysisConfig, run_analysis
from paysift.ai import (
    MappingAnswer,
    FieldChoice,
    MemoAnswer,
    draft_vendor_memo,
    suggest_mapping_ai,
    ungrounded_numbers,
    vendor_facts,
)
from paysift.demo import load_result, save_result
from paysift.export import build_workbook
from paysift.scoring import priority
from paysift.synthetic import generate
from paysift.validation import ranking_metrics, row_level_metrics

MAPPING = {"payment_id": "payment_id", "vendor": "vendor_name", "date": "payment_date", "amount": "amount",
           "invoice_number": "invoice_number", "department": "department", "payment_method": "payment_method"}


@pytest.fixture(scope="module")
def synthetic():
    df, planted = generate(seed=7, n_vendors=150)
    result = run_analysis(df.drop(columns="anomaly"), MAPPING, AnalysisConfig(), restrict_to_coverage=False,
                          today=pd.Timestamp("2026-01-01"))
    labels = pd.Series(df["anomaly"].values, index=range(1, len(df) + 1))
    return df, planted, result, labels


def test_strong_tests_find_every_planted_anomaly(synthetic):
    _, _, result, labels = synthetic
    m = row_level_metrics(result, labels).set_index("test")
    for t in ["duplicate_exact", "duplicate_invoice", "duplicate_near", "new_vendor_large",
              "weekend_holiday", "negative_amount"]:
        assert m.loc[t, "recall"] == 1.0, t
        assert m.loc[t, "precision"] >= 0.9, t


def test_ranking_puts_planted_vendors_on_top(synthetic):
    _, planted, result, _ = synthetic
    rank = ranking_metrics(result, planted)
    assert rank["precision_at_10"] >= 0.8
    assert rank["roc_auc"] >= 0.8


def test_score_formula():
    assert priority(80) == "High" and priority(40) == "Medium" and priority(39.9) == "Low"


def test_scores_are_explained_by_breakdown(synthetic):
    _, _, result, _ = synthetic
    r = result.vendor_ranking.set_index("vendor")
    bd = result.score_breakdown.groupby("vendor")["points"].sum()
    assert np.allclose(r["test_points"], bd.reindex(r.index), atol=0.11)
    assert np.allclose(r["risk_score"], r["test_points"] + r["materiality_points"], atol=0.11)


def test_save_load_and_excel_export(synthetic, tmp_path):
    _, _, result, _ = synthetic
    save_result(result, tmp_path)
    again = load_result(tmp_path)
    assert again.summary["payments_flagged"] == result.summary["payments_flagged"]
    wb = openpyxl.load_workbook(io.BytesIO(build_workbook(again, "test")))
    assert {"Summary", "Vendor Ranking", "Exceptions", "Methodology", "Benford"} <= set(wb.sheetnames)
    header = [c.value for c in wb["Exceptions"][1]]
    assert {"Reviewer", "Status", "Review notes", "Why flagged"} <= set(header)
    assert wb["Exceptions"].max_row == len(result.exceptions) + 1


def test_memo_guard_rejects_invented_numbers_and_accusations(synthetic):
    _, _, result, _ = synthetic
    facts = vendor_facts(result, result.vendor_ranking.iloc[0]["vendor"])
    assert not ungrounded_numbers(f"{facts['payments']} payments totalling {facts['total_paid']:,.2f}", facts)
    assert ungrounded_numbers("The vendor was overpaid by 123,456.78.", facts) == {123456.78}

    def invents(_):
        return MemoAnswer(summary="Overpaid by 987,654.32.", observations=["x"], suggested_steps=["y"])

    def accuses(_):
        return MemoAnswer(summary="This looks like fraud.", observations=["x"], suggested_steps=["y"])

    def fine(_):
        return MemoAnswer(summary=f"{facts['flagged_payments']} payments are exceptions for review.",
                          observations=["Duplicates found."], suggested_steps=["Request invoices."])

    assert draft_vendor_memo(facts, None, invents).source == "template"
    assert draft_vendor_memo(facts, None, accuses).source == "template"
    assert draft_vendor_memo(facts, None, fine).source == "gemini"
    assert draft_vendor_memo(facts, None).source == "template"  # no key, no model


def test_ai_mapping_is_validated():
    df = pd.DataFrame({"Bnf": ["Acme", "Beta"], "Amt": ["10", "20"], "Dt": ["2025-01-01", "2025-01-02"],
                       "Memo": ["a", "b"]})

    def model(_):
        return MappingAnswer(choices=[FieldChoice(field="vendor", column="Bnf"),
                                      FieldChoice(field="amount", column="Memo"),     # values do not fit
                                      FieldChoice(field="date", column="Dt"),
                                      FieldChoice(field="invoice_number", column="Nope")])  # not a column

    assert suggest_mapping_ai(df, "key", model) == {"vendor": "Bnf", "date": "Dt"}


def test_api_analyze_endpoint(synthetic):
    from fastapi.testclient import TestClient

    from api.main import app

    df, _, _, _ = synthetic
    csv = df.drop(columns="anomaly").head(3000).to_csv(index=False).encode()
    client = TestClient(app)
    resp = client.post("/analyze?restrict_to_coverage=false", files={"file": ("p.csv", csv, "text/csv")})
    assert resp.status_code == 200
    body = resp.json()
    assert body["summary"]["payments_analysed"] == 3000
    assert body["mapping"]["vendor"] == "vendor_name"
    assert isinstance(body["top_vendors"], list)
