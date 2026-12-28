"""Vendor name cleaning and near-duplicate vendor detection.

Two levels, on purpose:

* `normalize_vendor` makes a *safe* key: case, punctuation, spacing and legal
  suffixes ("Inc", "LLC", "Co.") are removed. Names with the same key are
  treated as the same vendor in every test.
* `find_name_variants` finds names that are *similar but not identical*
  (e.g. "ACME SUPPLY" vs "ACME SUPPLIES"). These are never merged
  automatically: they are reported as exceptions, because two vendor master
  records for one supplier is itself an audit finding (it can hide duplicate
  payments or let payments go to a look-alike vendor).
"""

from __future__ import annotations

import re

import numpy as np
import pandas as pd
from rapidfuzz import fuzz, process

LEGAL_SUFFIXES = {
    "INC", "INCORPORATED", "LLC", "LLP", "LP", "LTD", "LIMITED", "CO", "COMPANY",
    "CORP", "CORPORATION", "PC", "PLLC", "NFP", "PLC", "GMBH", "PVT", "PTY",
}


def normalize_vendor(name: str | None) -> str | None:
    if name is None or (isinstance(name, float) and np.isnan(name)) or name is pd.NA:
        return None
    s = str(name).upper().replace("&", " AND ")
    s = re.sub(r"[.']", "", s)  # U.S. -> US, O'HARE -> OHARE
    s = re.sub(r"[^A-Z0-9]+", " ", s).strip()
    s = re.sub(r"\bL L C\b", "LLC", s)
    tokens = s.split()
    if tokens and tokens[0] == "THE" and len(tokens) > 1:
        tokens = tokens[1:]
    # drop legal suffixes and site codes: "UNIVERSITY OF CHICAGO 03" is one of several addresses on file
    while len(tokens) > 1 and (tokens[-1] in LEGAL_SUFFIXES or re.fullmatch(r"0\d", tokens[-1])):
        tokens = tokens[:-1]
    return " ".join(tokens) or None


# Pension funds, banks, insurers and other public bodies. Large round payments to them are routine
# (pension contributions, debt service, tax transfers), so only the duplicate and name tests apply.
# This is a keyword list, so it will miss some and catch a few ordinary companies.
INSTITUTION = re.compile(
    r"\b(PENSIONS?|ANNUITY|RETIREMENT|A AND B FUND|PAYROLL|TREASURER|TREASURERS|TREASURY|CREDIT UNION|FCU|"
    r"(?<!FOOD )BANK|BANC|BOKF|COMPUTERSHARE|TRUST|BLUE CROSS|BLUE SHIELD|MET ?LIFE|"
    r"STATE OF|CITY OF|COUNTY|DEPARTMENT OF|DEPT OF|BOARD OF EDUCATION|AUTHORITY|COMMISSION|"
    r"(PARK|SCHOOL|WATER|FIRE|RECLAMATION) DISTRICT|INTERNAL REVENUE|SALES TAX)\b")


# Catch-all names that stand for many different payees. Comparing "this vendor's" payments is
# meaningless for them: two $50 payments to MISCELLANEOUS VENDOR usually went to two people.
PLACEHOLDER = re.compile(
    r"\bMISC(ELLANEOUS)? (VENDOR|PAYEE|SUPPLIER)S?\b|\bONE TIME (PAY )?(VENDOR|PAYEE|SUPPLIER)\b|"
    r"\b(VENDOR|SUPPLIER|PAYEE|NAME) (REDACTED|WITHHELD)\b|^(REDACTED|UNDISCLOSED|CONFIDENTIAL|WITHHELD|VARIOUS)$|"
    r"^(MISCELLANEOUS|MULTIPLE|VARIOUS|UNKNOWN)( (VENDOR|PAYEE|SUPPLIER)S?)?$|^SOCIAL SERVICES? (PROVIDER|CLIENT)S?$|"
    r"\bZERO INVOICE\b")


def payee_type(vendor: str) -> str:
    if PLACEHOLDER.search(vendor):
        return "Placeholder"
    return "Institution" if INSTITUTION.search(vendor) else "Vendor"


def add_vendor_keys(std: pd.DataFrame) -> pd.DataFrame:
    """Add `vendor` (clean key) and `payee_type`. The raw name is kept in `vendor_raw`."""
    uniques = std["vendor_raw"].dropna().unique()
    lookup = {u: normalize_vendor(u) for u in uniques}
    std = std.copy()
    std["vendor"] = std["vendor_raw"].map(lookup).astype("string")
    std["payee_type"] = std["vendor"].map({v: payee_type(v) for v in std["vendor"].dropna().unique()})
    return std


def _digits(s: str) -> str:
    return "".join(ch for ch in s if ch.isdigit())


def _is_variant(a: str, b: str) -> bool:
    """Extra rules that stop obvious false matches."""
    if _digits(a) != _digits(b):  # "SITE 04" vs "SITE 05" are different
        return False
    diff = set(a.split()) ^ set(b.split())
    if diff and all(len(t) == 1 for t in diff):  # "SMITH JOHN A" vs "SMITH JOHN B"
        return False
    return True


def find_name_variants(std: pd.DataFrame, threshold: float = 92) -> pd.DataFrame:
    """Group similar vendor keys into clusters.

    Blocking: only names sharing the same first letter are compared, which keeps
    this fast on tens of thousands of vendors (typos rarely hit the first letter).
    Similarity: rapidfuzz token_sort_ratio (word order does not matter).
    """
    stats = (
        std.dropna(subset=["vendor"])
        .groupby("vendor")
        .agg(payments=("amount", "size"), total=("amount", "sum"),
             raw_names=("vendor_raw", lambda s: " | ".join(sorted(s.unique())[:5])))
        .reset_index()
    )
    stats = stats[stats["vendor"].str.len() >= 5]
    parent: dict[str, str] = {}

    def find(x):
        while parent.get(x, x) != x:
            x = parent[x]
        return x

    pair_scores: dict[tuple[str, str], float] = {}
    for _, block in stats.groupby(stats["vendor"].str[0]):
        names = block["vendor"].tolist()
        if len(names) < 2:
            continue
        m = process.cdist(names, names, scorer=fuzz.token_sort_ratio, score_cutoff=threshold, workers=-1)
        ii, jj = np.nonzero(np.triu(m, k=1))
        for i, j in zip(ii, jj):
            a, b = names[i], names[j]
            if _is_variant(a, b):
                pair_scores[(a, b)] = float(m[i, j])
                parent[find(a)] = find(b)
    if not pair_scores:
        return pd.DataFrame(columns=["cluster_id", "vendor", "payments", "total", "raw_names", "best_match_score"])
    members = {v for pair in pair_scores for v in pair}
    best = {}
    for (a, b), s in pair_scores.items():
        best[a] = max(best.get(a, 0), s)
        best[b] = max(best.get(b, 0), s)
    out = stats[stats["vendor"].isin(members)].copy()
    out["root"] = out["vendor"].map(find)
    out["best_match_score"] = out["vendor"].map(best).round(1)
    # number clusters by total spend so the biggest come first
    order = out.groupby("root")["total"].sum().sort_values(ascending=False).index
    out["cluster_id"] = out["root"].map({r: i + 1 for i, r in enumerate(order)})
    return (
        out.drop(columns="root")
        .sort_values(["cluster_id", "payments"], ascending=[True, False])
        .reset_index(drop=True)[["cluster_id", "vendor", "payments", "total", "raw_names", "best_match_score"]]
    )
