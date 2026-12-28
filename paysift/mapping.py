"""Map any payments file onto the standard structure.

Approach (rule-based, explainable):
1. Score every (column, standard field) pair on how similar the header is to a
   list of known synonyms.
2. Check the column's values fit the field (amounts parse as numbers, dates
   parse as dates, vendor names look like text).
3. Assign greedily, best score first, one column per field.

The user always confirms the suggestion. The optional AI helper
(paysift.ai.suggest_mapping_ai) is only used when this is not confident.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

import numpy as np
import pandas as pd
from rapidfuzz import fuzz

from paysift.config import REQUIRED_FIELDS, STANDARD_FIELDS

SYNONYMS: dict[str, list[str]] = {
    "vendor": [
        "vendor", "vendor name", "payee", "payee name", "supplier", "supplier name",
        "vendor description", "vendor legal name", "claimant", "beneficiary", "merchant",
        "recipient", "pay to",
    ],
    "amount": [
        "amount", "payment amount", "amt", "paid amount", "net amount", "amount dollars",
        "amount paid", "value", "line amount", "payment value", "transaction amount",
        "check amount", "disbursement amount",
    ],
    "date": [
        "date", "payment date", "check date", "paid date", "posting date", "date of check",
        "disbursement date", "transaction date", "value date", "date paid", "issue date",
    ],
    "payment_id": [
        "voucher", "voucher number", "voucher no", "payment no", "payment number",
        "payment id", "check number", "check no", "document number", "transaction id",
        "dis doc id", "doc id",
    ],
    "invoice_number": [
        "invoice", "invoice number", "invoice no", "invoice code", "invoice id",
        "claim number", "claim id", "inv no", "bill number",
    ],
    "department": [
        "department", "dept", "department name", "agency", "cost center", "cost centre",
        "business unit", "deptid descr", "dept desc", "unit name", "division",
    ],
    "contract": [
        "contract", "contract number", "contract no", "contract id", "agreement number",
    ],
    "reference": [
        "po", "po number", "purchase order", "reference", "ref",
    ],
    "payment_method": [
        "payment method", "method", "pay type", "payment type", "pay method",
    ],
    "description": [
        "description", "account description", "account descr", "expense", "memo",
        "purpose", "object", "expense account", "commodity description", "category",
    ],
    "status": ["status", "payment status", "check status", "invoice status", "paid void"],
}

DATE_FORMATS = [
    "%Y-%m-%d", "%Y-%m-%dT%H:%M:%S.%f", "%Y-%m-%dT%H:%M:%S", "%Y-%m-%d %H:%M:%S",
    "%m/%d/%Y", "%d/%m/%Y", "%m/%d/%y", "%d/%m/%y", "%d-%m-%Y", "%Y/%m/%d",
    "%d %b %Y", "%d-%b-%Y", "%d-%b-%y", "%b %d, %Y",
]


def normalize_header(h: str) -> str:
    h = re.sub(r"([a-z])([A-Z])", r"\1 \2", str(h))  # camelCase -> camel Case
    return re.sub(r"[^a-z0-9]+", " ", h.lower()).strip()


def header_score(header: str, field_name: str) -> float:
    """0-100 similarity between a column header and a field's synonyms."""
    h = normalize_header(header)
    if not h:
        return 0.0
    return max(fuzz.ratio(h, s) for s in SYNONYMS[field_name])


# ---------------------------------------------------------------- value parsing

_CURRENCY = re.compile(r"[\$£€₹,\s]|USD|GBP|EUR|INR", re.IGNORECASE)


def parse_amount(values: pd.Series) -> pd.Series:
    """Parse amounts like '$1,234.50', '(99.00)' or '120.00 CR' into floats.

    Unparseable values become NaN (counted by the data quality report).
    """
    if pd.api.types.is_numeric_dtype(values):
        return values.astype(float)
    s = values.astype("string").str.strip()
    negative = s.str.match(r"^\(.*\)$", na=False) | s.str.upper().str.endswith("CR", na=False)
    s = s.str.replace(r"(?i)cr$", "", regex=True).str.strip("()")
    s = s.str.replace(_CURRENCY, "", regex=True)
    out = pd.to_numeric(s, errors="coerce").astype(float)
    return out.where(~negative, -out.abs())


@dataclass
class DateParse:
    values: pd.Series
    fmt: str
    ambiguous: bool = False


def parse_dates(values: pd.Series) -> DateParse:
    """Try known formats and keep the one that parses the most values.

    Flags day/month ambiguity (e.g. 03/04/2025 could be March or April) when
    both a US and a European format parse everything equally well.
    """
    if pd.api.types.is_datetime64_any_dtype(values):
        return DateParse(pd.to_datetime(values).dt.normalize(), "native")
    s = values.astype("string").str.strip()
    sample = s.dropna().head(2000)
    if sample.empty:
        return DateParse(pd.Series(pd.NaT, index=values.index), "none")
    rates = {}
    for fmt in DATE_FORMATS:
        rates[fmt] = pd.to_datetime(sample, format=fmt, errors="coerce").notna().mean()
    best = max(rates, key=rates.get)
    ambiguous = (
        best in ("%m/%d/%Y", "%d/%m/%Y")
        and rates["%m/%d/%Y"] == rates["%d/%m/%Y"]
        and rates[best] > 0
    )
    if rates[best] < 0.5:
        parsed = pd.to_datetime(s, format="mixed", errors="coerce")
        return DateParse(parsed.dt.normalize(), "mixed")
    parsed = pd.to_datetime(s, format=best, errors="coerce")
    return DateParse(parsed.dt.normalize(), best, ambiguous)


def type_fit(series: pd.Series, field_name: str) -> float:
    """0-1: how well the values fit the field type."""
    sample = series.dropna().head(1000)
    if sample.empty:
        return 0.0
    if field_name == "amount":
        return float(parse_amount(sample).notna().mean())
    if field_name == "date":
        return float(parse_dates(sample).values.notna().mean())
    if field_name == "vendor":
        text = sample.astype(str)
        letters = text.str.contains(r"[A-Za-z]{2,}", regex=True).mean()
        return float(letters)
    return 1.0


# ---------------------------------------------------------------- suggestion


@dataclass
class FieldMatch:
    column: str
    confidence: float  # 0-1
    reason: str


@dataclass
class MappingSuggestion:
    matches: dict[str, FieldMatch] = field(default_factory=dict)

    @property
    def mapping(self) -> dict[str, str]:
        return {f: m.column for f, m in self.matches.items()}

    @property
    def missing_required(self) -> list[str]:
        return [f for f in REQUIRED_FIELDS if f not in self.matches]

    @property
    def confident(self) -> bool:
        return not self.missing_required and all(
            self.matches[f].confidence >= 0.7 for f in REQUIRED_FIELDS
        )


def suggest_mapping(df: pd.DataFrame, min_score: float = 60) -> MappingSuggestion:
    """Suggest which column holds each standard field."""
    candidates = []
    for col in df.columns:
        for f in STANDARD_FIELDS:
            hs = header_score(col, f)
            if hs < min_score:
                continue
            fit = type_fit(df[col], f) if f in REQUIRED_FIELDS else 1.0
            if f in REQUIRED_FIELDS and fit < 0.8:
                continue
            candidates.append((hs / 100 * fit, f, col, hs, fit))
    candidates.sort(reverse=True)
    out = MappingSuggestion()
    used: set[str] = set()
    for conf, f, col, hs, fit in candidates:
        if f in out.matches or col in used:
            continue
        out.matches[f] = FieldMatch(col, round(conf, 2), f"header match {hs:.0f}/100, values fit {fit:.0%}")
        used.add(col)
    return out


# ---------------------------------------------------------------- standardise


@dataclass
class ParseReport:
    rows_in: int
    unparsed_amount: int
    unparsed_date: int
    missing_vendor: int
    date_format: str
    date_ambiguous: bool


def standardize(df: pd.DataFrame, mapping: dict[str, str]) -> tuple[pd.DataFrame, ParseReport]:
    """Return a DataFrame with the standard columns, plus a parse report.

    Rows keep a `row_id` pointing back to the original file (1-based, like a
    spreadsheet row number excluding the header).
    """
    missing = [f for f in REQUIRED_FIELDS if f not in mapping]
    if missing:
        raise ValueError(f"Mapping is missing required fields: {missing}")
    unknown = [c for c in mapping.values() if c not in df.columns]
    if unknown:
        raise ValueError(f"These columns are not in the file: {unknown}")
    out = pd.DataFrame({"row_id": np.arange(1, len(df) + 1)}, index=df.index)
    out["vendor_raw"] = df[mapping["vendor"]].astype("string").str.strip().replace("", pd.NA)
    out["amount"] = parse_amount(df[mapping["amount"]])
    dp = parse_dates(df[mapping["date"]])
    out["date"] = dp.values
    for f in ("payment_id", "invoice_number", "department", "contract", "reference", "payment_method", "description",
              "status"):
        if f in mapping and mapping[f]:
            out[f] = df[mapping[f]].astype("string").str.strip().replace("", pd.NA)
    report = ParseReport(
        rows_in=len(df),
        unparsed_amount=int(out["amount"].isna().sum() - df[mapping["amount"]].isna().sum()),
        unparsed_date=int(out["date"].isna().sum() - df[mapping["date"]].isna().sum()),
        missing_vendor=int(out["vendor_raw"].isna().sum()),
        date_format=dp.fmt,
        date_ambiguous=dp.ambiguous,
    )
    return out.reset_index(drop=True), report
