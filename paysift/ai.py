"""Two small, optional Gemini helpers. Neither can change a flag, a score or a number.

1. suggest_mapping_ai: matches unusual column headers ("Bnf", "PstDt") to the standard fields.
   Gemini sees the headers and the *shape* of five sample values ("Acme 42" becomes "Aaaa 99"),
   never the values themselves. The user confirms the result.

2. draft_memo: writes a review memo for one vendor. PaySift writes every fact and number itself.
   Gemini only suggests what to check next, and is told which tests were triggered: no vendor
   name, no amounts. Each suggestion must pass a strict check or a standard list is used.
"""

from __future__ import annotations

import json
import os
import re
from collections.abc import Callable
from dataclasses import dataclass

import pandas as pd
from pydantic import BaseModel, Field

from paysift.checks import TEST_LABELS
from paysift.config import FIELD_DESCRIPTIONS, REQUIRED_FIELDS, STANDARD_FIELDS
from paysift.insights import plain_reasons
from paysift.mapping import type_fit
from paysift.pipeline import AnalysisResult

DEFAULT_MODEL = "gemini-3.1-flash-lite"  # override with GEMINI_MODEL


def get_api_key(explicit: str | None = None) -> str | None:
    return explicit or os.environ.get("GEMINI_API_KEY")


def ask_gemini(prompt: str, schema: type[BaseModel], api_key: str) -> BaseModel:
    """One request that must come back in the given structure."""
    from google import genai  # imported here so the app runs without the package
    from google.genai import types

    client = genai.Client(api_key=api_key, http_options=types.HttpOptions(timeout=30_000))
    response = client.models.generate_content(
        model=os.environ.get("GEMINI_MODEL", DEFAULT_MODEL), contents=prompt,
        config=types.GenerateContentConfig(response_mime_type="application/json", response_schema=schema,
                                           temperature=0))
    return response.parsed


# ------------------------------------------------------------------ 1. column matching


class FieldChoice(BaseModel):
    field: str = Field(description="One of the standard field names")
    column: str | None = Field(description="Exact column name from the file, or null if none fits")


class MappingAnswer(BaseModel):
    choices: list[FieldChoice]


def shape(value) -> str:
    """'Acme Ltd 42' -> 'Aaaa Aaa 99': shows the format of a value without the value."""
    text = str(value)[:30]
    return re.sub(r"[^\W\d_]", lambda m: "A" if m.group().isupper() else "a", re.sub(r"\d", "9", text))


def mapping_prompt(df: pd.DataFrame) -> str:
    shapes = {str(c): [shape(v) for v in df[c].dropna().head(5)] for c in df.columns}
    return ("Match the columns of a payments file to standard fields.\n"
            f"Standard fields: {json.dumps(FIELD_DESCRIPTIONS)}\n"
            f"File columns, with the format of sample values (A/a = letter, 9 = digit): {json.dumps(shapes)}\n"
            "For each standard field return the best column, or null if none fits. Use each column once.")


def suggest_mapping_ai(df: pd.DataFrame, api_key: str, ask: Callable = ask_gemini) -> dict[str, str]:
    """Suggested {field: column}. Columns that do not exist or whose values do not fit are dropped."""
    mapping: dict[str, str] = {}
    for choice in ask(mapping_prompt(df), MappingAnswer, api_key).choices:
        usable = (choice.field in STANDARD_FIELDS and choice.field not in mapping
                  and choice.column in df.columns and choice.column not in mapping.values())
        if usable and (choice.field not in REQUIRED_FIELDS or type_fit(df[choice.column], choice.field) >= 0.8):
            mapping[choice.field] = choice.column
    return mapping


# ------------------------------------------------------------------ 2. review memo


class NextSteps(BaseModel):
    steps: list[str] = Field(description="3 to 5 things for the auditor to check, one sentence each")


STEP_STARTS = ("Ask", "Check", "Compare", "Confirm", "Match", "Obtain", "Request", "Review", "Trace", "Verify")
# Words that accuse someone or state something as already proven.
ACCUSING = re.compile(r"\b(fraud\w*|embezzl\w*|theft|steal\w*|stole\w*|criminal\w*|kickback\w*|illegal\w*|"
                      r"false|fake\w*|deliberate\w*|intentional\w*|collu\w*|brib\w*|launder\w*|corrupt\w*|misconduct|guilt\w*|"
                      r"suspicious\w*|dishonest\w*)\b", re.IGNORECASE)
NUMBER = re.compile(r"\d|\b(two|three|four|five|six|seven|eight|nine|ten|dozen\w*|hundred\w*|thousand\w*|million\w*|"
                    r"billion\w*)\b", re.IGNORECASE)

STANDARD_STEPS = {
    "duplicate": "Compare the invoices behind the repeated payments and check the vendor statement for a credit.",
    "split_payment": "Check whether the split payments relate to one purchase, and who approved them.",
    "just_below_threshold": "Review who approved the payments just under the limit.",
    "vendor_outlier": "Match the unusually large payments to a contract, order or invoice.",
    "new_vendor_large": "Verify how the vendor was set up and approved.",
    "name_variant": "Check the vendor list for a second record with the same address or bank account.",
    "negative_amount": "Trace the credits to the original payments.",
}


@dataclass
class Memo:
    text: str
    source: str  # "gemini" or "standard"
    note: str = ""


def step_problem(step: str) -> str | None:
    """Why a suggested step is not acceptable, or None. Steps may ask for checks, not make claims."""
    if not step.startswith(STEP_STARTS):
        return "it does not start with a checking word"
    if NUMBER.search(step):
        return "it contains a number"
    if ACCUSING.search(step):
        return "it implies wrongdoing"
    if len(step) > 220:
        return "it is too long"
    return None


def draft_memo(result: AnalysisResult, vendor: str, api_key: str | None, ask: Callable = ask_gemini) -> Memo:
    row = result.vendor_ranking.set_index("vendor").loc[vendor]
    flags = result.exceptions[result.exceptions["vendor"] == vendor]
    tests = list(flags["test"].unique())
    steps = [s for key, s in STANDARD_STEPS.items() if any(t.startswith(key) for t in tests)] \
        or ["Obtain the invoice and approval record for each flagged payment."]
    source, note = "standard", "Next steps come from PaySift's standard list."

    if api_key:
        prompt = (f"An internal auditor is reviewing a vendor. These audit tests were triggered: "
                  f"{json.dumps([TEST_LABELS[t] for t in tests])}. Suggest 3 to 5 checks to do next. Each is one "
                  f"sentence starting with one of {', '.join(STEP_STARTS)}. Name the document or person to go to. "
                  "Use no numbers, state no conclusions and never imply wrongdoing.")
        try:
            suggested = [s.strip() for s in ask(prompt, NextSteps, api_key).steps]
            problems = [p for p in map(step_problem, suggested) if p]
            if not suggested or problems:
                note = f"Gemini's suggestions were rejected ({problems[0] if problems else 'empty answer'}). {note}"
            else:
                steps, source, note = suggested, "gemini", "Next steps were suggested by Gemini. Use your judgement."
        except Exception as error:  # no network, quota, bad key: the memo still works
            note = f"Gemini was unavailable ({type(error).__name__}). {note}"

    main = flags.dropna(subset=["row_id"]).sort_values("amount", ascending=False).drop_duplicates("row_id").head(5)
    text = "\n".join([
        f"**Vendor:** {vendor} (recorded as {row['raw_names']})", "",
        f"**Priority:** {row['priority']}, rank {row['rank']:,} of {len(result.vendor_ranking):,} flagged vendors", "",
        f"{row['flagged_payments']:,} of {row['payments']:,} payments are on the review list, worth "
        f"${row['flagged_amount']:,.2f} of ${row['total_paid']:,.2f} paid.", "",
        "**Why it was flagged**", *[f"- {r}" for r in plain_reasons(result, vendor)], "",
        "**Largest flagged payments**",
        *[f"- {f.date:%Y-%m-%d}: ${f.amount:,.2f}. {f.detail}" for f in main.itertuples()], "",
        "**What to check next**", *[f"- {s}" for s in steps], "",
        "_A flag is a reason to look, not a finding of error or wrongdoing._",
    ])
    return Memo(text, source, note)
