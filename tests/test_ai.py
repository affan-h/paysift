"""The AI helpers, with a stand-in for Gemini. No network needed."""

import pandas as pd
import pytest

from paysift.ai import (
    FieldChoice,
    MappingAnswer,
    NextSteps,
    draft_memo,
    mapping_prompt,
    step_problem,
    suggest_mapping_ai,
)
from paysift.demo import RESULTS_DIR, load_result

DF = pd.DataFrame({"Bnf": ["Acme 42", "Beta"], "Amt": ["10", "20"], "Dt": ["2025-01-01", "2025-01-02"],
                   "Memo": ["a", "b"]})


def test_mapping_prompt_never_contains_the_values():
    prompt = mapping_prompt(DF)
    assert "Acme" not in prompt and "42" not in prompt and "Aaaa 99" in prompt


def test_suggested_mapping_is_checked_against_the_file():
    def model(prompt, schema, key):
        return MappingAnswer(choices=[FieldChoice(field="vendor", column="Bnf"),
                                      FieldChoice(field="amount", column="Memo"),           # values do not fit
                                      FieldChoice(field="date", column="Dt"),
                                      FieldChoice(field="invoice_number", column="Nope")])  # not a column
    assert suggest_mapping_ai(DF, "key", model) == {"vendor": "Bnf", "date": "Dt"}


@pytest.mark.parametrize("bad", [
    "All 842 payments were duplicates.",
    "The vendor deliberately submitted false invoices to steal from the city.",
    "Two hundred payments were illegal.",
    "Check why the vendor was overpaid by $3.2B.",
    "Review the two hundred payments.",
    "Review the fraudulent invoices.",
])
def test_claims_numbers_and_accusations_are_rejected(bad):
    assert step_problem(bad)


def test_memo_facts_come_from_paysift_and_bad_steps_are_replaced():
    result = load_result(RESULTS_DIR / "synthetic")
    row = result.vendor_ranking.iloc[0]
    seen = []

    def model(steps):
        def ask(prompt, schema, key):
            seen.append(prompt)
            return NextSteps(steps=steps)
        return ask

    good = draft_memo(result, row["vendor"], "key", model(["Obtain the original invoice from accounts payable."]))
    bad = draft_memo(result, row["vendor"], "key", model(["Obtain the invoice.", "Report the fraud."]))
    none = draft_memo(result, row["vendor"], None)
    assert (good.source, bad.source, none.source) == ("gemini", "standard", "standard")
    assert "fraud" not in bad.text and "rejected" in bad.note
    assert f"${row['flagged_amount']:,.2f}" in good.text
    assert row["vendor"] not in seen[0]  # the vendor's name is never sent
