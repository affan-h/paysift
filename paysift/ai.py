"""Optional AI helpers (Google Gemini). PaySift works fully without them.

Two small, bounded features:

1. suggest_mapping_ai: when the rule-based column mapping is not confident
   (odd headers like "Amt_USD_net" or "Bnf"), ask Gemini which column holds
   which field. The answer is checked: columns must exist and the values
   must fit the field before the suggestion is shown to the user to confirm.

2. draft_vendor_memo: turn one vendor's computed exceptions into a short
   review memo an auditor can paste into a workpaper. Gemini only rewrites
   facts PaySift has already computed, and a guard rejects any memo that
   contains a number not present in those facts (so the model cannot invent
   figures) or that uses words like "fraud". If the guard fails, or there is
   no API key, a deterministic template memo is used instead.
"""

from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass, field

import pandas as pd
from pydantic import BaseModel, Field

from paysift.checks import TEST_LABELS
from paysift.config import FIELD_DESCRIPTIONS, REQUIRED_FIELDS, STANDARD_FIELDS
from paysift.mapping import _type_fit
from paysift.pipeline import AnalysisResult

DEFAULT_MODEL = "gemini-3.1-flash-lite"  # override with GEMINI_MODEL
BANNED_WORDS = re.compile(r"\b(fraud\w*|embezzl\w*|theft|stole\w*|criminal|kickback\w*)\b", re.IGNORECASE)


def get_api_key(explicit: str | None = None) -> str | None:
    return explicit or os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")


def _client(api_key: str):
    from google import genai  # imported lazily so the app runs without the package configured
    from google.genai import types

    timeout_ms = int(os.environ.get("GEMINI_TIMEOUT_MS", "90000"))
    return genai.Client(api_key=api_key, http_options=types.HttpOptions(timeout=timeout_ms))


def _model() -> str:
    return os.environ.get("GEMINI_MODEL", DEFAULT_MODEL)


# ------------------------------------------------------------------ mapping


class FieldChoice(BaseModel):
    field: str = Field(description="One of the standard field names")
    column: str | None = Field(description="Exact column name from the file, or null if none fits")


class MappingAnswer(BaseModel):
    choices: list[FieldChoice]


def suggest_mapping_ai(df: pd.DataFrame, api_key: str, generate=None) -> dict[str, str]:
    """Ask Gemini to map columns. Sends column names and 5 sample rows only.

    `generate` can be injected for testing: a function(prompt) -> MappingAnswer.
    """
    sample = df.head(5).astype(str).to_dict(orient="records")
    prompt = (
        "You map columns of a payments file to a standard structure for an audit tool.\n"
        f"Standard fields: {json.dumps(FIELD_DESCRIPTIONS)}\n"
        f"File columns: {json.dumps(list(map(str, df.columns)))}\n"
        f"Sample rows: {json.dumps(sample, default=str)[:6000]}\n"
        "For each standard field return the single best column, or null if none fits. "
        "Use each column at most once. 'amount' must be the amount of each row, not a total repeated "
        "on every line."
    )
    if generate is None:
        from google.genai import types

        def generate(p):
            client = _client(api_key)  # keep a reference: the SDK closes unreferenced clients
            resp = client.models.generate_content(
                model=_model(), contents=p,
                config=types.GenerateContentConfig(response_mime_type="application/json",
                                                   response_schema=MappingAnswer, temperature=0))
            return resp.parsed

    answer: MappingAnswer = generate(prompt)
    out: dict[str, str] = {}
    used: set[str] = set()
    for ch in answer.choices:
        if ch.field not in STANDARD_FIELDS or not ch.column or ch.column not in df.columns or ch.column in used:
            continue
        if ch.field in REQUIRED_FIELDS and _type_fit(df[ch.column], ch.field) < 0.8:
            continue  # model guessed a column whose values do not fit
        out[ch.field] = ch.column
        used.add(ch.column)
    return out


# ------------------------------------------------------------------ vendor memo


def vendor_facts(result: AnalysisResult, vendor: str, max_rows: int = 12) -> dict:
    """Everything the memo may say, computed by PaySift. Nothing else is sent."""
    r = result.vendor_ranking.set_index("vendor").loc[vendor]
    pay = result.payments[result.payments["vendor"] == vendor]
    exc = result.exceptions[result.exceptions["vendor"] == vendor]
    tests = (result.score_breakdown[result.score_breakdown["vendor"] == vendor]
             [["test_label", "hits", "points"]].to_dict(orient="records"))
    rows = (exc.dropna(subset=["row_id"]).sort_values("amount", ascending=False).head(max_rows))
    return {
        "vendor": vendor,
        "names_as_recorded": str(r["raw_names"]),
        "risk_rank": int(r["rank"]),
        "vendors_ranked": int(len(result.vendor_ranking)),
        "risk_score": float(r["risk_score"]),
        "priority": str(r["priority"]),
        "payments": int(r["payments"]),
        "total_paid": round(float(r["total_paid"]), 2),
        "first_payment": f"{pay['date'].min():%Y-%m-%d}",
        "last_payment": f"{pay['date'].max():%Y-%m-%d}",
        "flagged_payments": int(r["flagged_payments"]),
        "flagged_amount": round(float(r["flagged_amount"]), 2),
        "pct_of_vendor_spend_flagged": None if pd.isna(r["pct_of_vendor_spend_flagged"])
        else float(r["pct_of_vendor_spend_flagged"]),
        "tests": tests,
        "examples": [
            {"test": TEST_LABELS.get(t, t), "date": f"{d:%Y-%m-%d}" if pd.notna(d) else None,
             "amount": round(float(a), 2), "why": str(w)}
            for t, d, a, w in zip(rows["test"], rows["date"], rows["amount"], rows["detail"])
        ],
        "vendor_level_flags": [
            {"test": TEST_LABELS.get(t, t), "why": str(w)}
            for t, w in zip(exc.loc[exc["row_id"].isna(), "test"], exc.loc[exc["row_id"].isna(), "detail"])
        ],
    }


_NUM = re.compile(r"(?<![A-Za-z])-?\$?\d[\d,]*(?:\.\d+)?%?")


def _numbers(text: str) -> set[float]:
    out = set()
    for m in _NUM.findall(text):
        s = m.replace("$", "").replace(",", "").rstrip("%")
        try:
            out.add(round(abs(float(s)), 2))
        except ValueError:
            pass
    return out


def ungrounded_numbers(memo: str, facts: dict) -> set[float]:
    """Numbers in the memo that do not appear anywhere in the facts.

    Dates are split into parts (2025, 03, 14) and small counting words like
    '1' or '2' are allowed so ordinary phrasing is not rejected.
    """
    fact_text = json.dumps(facts)
    allowed = _numbers(fact_text) | _numbers(re.sub(r"[-/]", " ", fact_text))
    allowed |= {float(i) for i in range(0, 11)}
    # allow the same number rounded to fewer decimals (e.g. 1,234,567.89 written as 1,234,568 or 1.23M)
    expanded = set(allowed)
    for a in allowed:
        expanded |= {round(a), round(a, 1), round(a / 1e3, 1), round(a / 1e6, 1), round(a / 1e6, 2),
                     round(a / 1e9, 2), round(a / 1e3), round(a / 1e6)}
    return {n for n in _numbers(memo) if n not in expanded}


@dataclass
class Memo:
    text: str
    source: str  # "gemini" or "template"
    warnings: list[str] = field(default_factory=list)


def template_memo(facts: dict) -> str:
    lines = [
        f"**Vendor:** {facts['vendor']} (recorded as: {facts['names_as_recorded']})",
        "",
        f"**Priority:** {facts['priority']}: risk score {facts['risk_score']}, rank {facts['risk_rank']} of "
        f"{facts['vendors_ranked']} flagged vendors.",
        "",
        f"Between {facts['first_payment']} and {facts['last_payment']} the vendor received {facts['payments']:,} "
        f"payments totalling {facts['total_paid']:,.2f}. {facts['flagged_payments']:,} payments worth "
        f"{facts['flagged_amount']:,.2f} were raised as exceptions for review.",
        "",
        "**What was flagged**",
    ]
    lines += [f"- {t['test_label']}: {t['hits']} hit(s)" for t in facts["tests"]]
    if facts["examples"]:
        lines += ["", "**Largest examples**"]
        lines += [f"- {e['date']}: {e['amount']:,.2f}: {e['test']}. {e['why']}" for e in facts["examples"][:6]]
    lines += [
        "",
        "**Suggested review steps**",
        "- Obtain the invoices and approval records for the payments listed above.",
        "- For duplicates, confirm with the vendor statement whether both payments were received and whether "
        "a credit was issued.",
        "- For split or just-below-limit payments, check who approved them and whether they relate to one "
        "purchase.",
        "- For name variants, check the vendor master file for duplicate records and bank details.",
        "",
        "_These are exceptions for review, not findings of error or wrongdoing._",
    ]
    return "\n".join(lines)


class MemoAnswer(BaseModel):
    summary: str = Field(description="2-3 sentences: why this vendor is on the review list")
    observations: list[str] = Field(description="3-6 bullet points, each citing the facts")
    suggested_steps: list[str] = Field(description="3-5 concrete audit steps (documents to request, checks)")


def draft_vendor_memo(facts: dict, api_key: str | None, generate=None) -> Memo:
    """Draft a memo with Gemini; fall back to the template if unavailable or ungrounded."""
    if not api_key and generate is None:
        return Memo(template_memo(facts), "template", ["No Gemini API key: template memo shown."])
    prompt = (
        "You are assisting an internal auditor. Write a short review memo about one vendor using ONLY the "
        "facts in the JSON below. Rules:\n"
        "- Use only numbers that appear in the facts; do not calculate new figures, totals or percentages.\n"
        "- Call flagged items 'exceptions for review'. Never say or imply fraud, theft or wrongdoing.\n"
        "- Be specific and concise, in plain business English.\n"
        f"FACTS:\n{json.dumps(facts, default=str)}"
    )
    try:
        if generate is None:
            from google.genai import types

            def generate(p):
                client = _client(api_key)
                resp = client.models.generate_content(
                    model=_model(), contents=p,
                    config=types.GenerateContentConfig(response_mime_type="application/json",
                                                       response_schema=MemoAnswer, temperature=0.2))
                return resp.parsed

        try:
            ans: MemoAnswer = generate(prompt)
        except Exception as first:  # one retry for transient server errors (503 / 504)
            if "Server" not in type(first).__name__:
                raise
            ans = generate(prompt)
        text = "\n".join([
            f"**Vendor:** {facts['vendor']}  |  **Priority:** {facts['priority']} (score {facts['risk_score']})",
            "", ans.summary, "", "**Observations**", *[f"- {o}" for o in ans.observations],
            "", "**Suggested review steps**", *[f"- {s}" for s in ans.suggested_steps],
            "", "_These are exceptions for review, not findings of error or wrongdoing._",
        ])
    except Exception as exc:  # network, quota, bad key, schema: never break the app
        return Memo(template_memo(facts), "template", [f"Gemini unavailable ({type(exc).__name__}); template shown."])

    problems = []
    bad = ungrounded_numbers(text, facts)
    if bad:
        problems.append("numbers not in the computed facts: " + ", ".join(f"{b:g}" for b in sorted(bad)[:5]))
    if BANNED_WORDS.search(text):
        problems.append("language implying wrongdoing")
    if problems:
        return Memo(template_memo(facts), "template",
                    ["AI draft rejected by the grounding check (" + "; ".join(problems) + "); template shown."])
    return Memo(text, "gemini")
