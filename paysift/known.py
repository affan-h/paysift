"""Compare PaySift's flags with duplicate payments that a city confirmed itself.

When a vendor is paid twice and gives the money back, some cities describe the credit in their open data, for
example "CREDIT FOR DUPLICATE PAYMENT". So for those payments the right answer is known.
"""

from __future__ import annotations

import re

import pandas as pd

from paysift.config import AnalysisConfig

CONFIRMED = re.compile(r"DUP(?:LICATE|L)?\.? *(?:PAY|PMT|PYMT|INV|CHECK|CK)|PAID TWICE|PD TWICE|"
                       r"DOUBLE *(?:PAY|PMT|PD|PAID)", re.I)
DUPLICATE_TESTS = ["duplicate_exact", "duplicate_invoice", "duplicate_near", "duplicate_lookalike"]


def confirmed_duplicates(result, raw: pd.DataFrame, mapping: dict) -> pd.DataFrame:
    """One row per confirmed duplicate: the vendor, the amount given back, and whether both payments are in the file."""
    m = {k: raw[v] for k, v in mapping.items()}
    lines = pd.DataFrame({"raw": m["vendor"].str.strip(), "amount": pd.to_numeric(m["amount"]), "text": m["description"],
                          "invoice": m["invoice_number"].fillna(""), "payment": m["payment_id"].fillna(""),
                          "date": pd.to_datetime(m["date"], errors="coerce")})
    names = result.payments.drop_duplicates("vendor_raw").set_index("vendor_raw")["vendor"]
    lines["vendor"] = lines["raw"].map(names)
    marked = lines["text"].fillna("").str.contains(CONFIRMED) | lines["invoice"].str.contains("DUPLICATE", case=False)
    credits = (lines[marked & (lines["amount"] < 0)].dropna(subset=["vendor", "date"])
               .groupby(["vendor", "payment", "invoice", "date"], as_index=False)
               .agg(amount=("amount", "sum"), text=("text", "first")))
    credits["amount"] = -credits["amount"].round(2)
    invoices = lines.groupby(["vendor", "payment", "invoice", "date"], as_index=False)["amount"].sum()
    invoices["amount"] = invoices["amount"].round(2)
    pairs = credits.merge(invoices, on=["vendor", "amount"], suffixes=("", "_paid"))
    pairs = pairs[(pairs["date_paid"] <= pairs["date"]) & (pairs["date_paid"] >= pairs["date"] - pd.DateOffset(years=2))]
    copies = pairs.groupby(["vendor", "payment", "invoice", "date"])["payment_paid"].nunique()
    credits["both_in_file"] = credits.set_index(["vendor", "payment", "invoice", "date"]).index.map(copies).fillna(0) >= 2
    billed = invoices.groupby(["vendor", "amount"])["date"].nunique()
    credits["days_billed"] = pd.MultiIndex.from_frame(credits[["vendor", "amount"]]).map(billed).fillna(0)
    return credits


def explain(c, cfg: AnalysisConfig) -> str:
    """Why a confirmed duplicate was not found, in words."""
    reasons = []
    if c.days_billed >= cfg.standing_price_days:
        reasons.append("The vendor bills this amount regularly")
    if c.amount < cfg.near_duplicate_min:
        reasons.append(f"Under ${cfg.near_duplicate_min:,.0f}")
    return ". ".join(reasons) or f"More than {cfg.near_duplicate_days} days apart"


def compare_with_labels(result, raw: pd.DataFrame, mapping: dict) -> pd.DataFrame:
    """One row per confirmed duplicate: found, missed or can't be checked, and why."""
    cases = confirmed_duplicates(result, raw, mapping)
    flags = result.exceptions[result.exceptions["test"].isin(DUPLICATE_TESTS)]

    def why(c) -> str | None:
        """PaySift's reason for flagging this payment before the credit, or None if it did not."""
        hits = flags[(flags["vendor"] == c.vendor) & ((flags["amount"] - c.amount).abs() < 0.01)
                     & flags["date"].between(c.date - pd.DateOffset(years=2), c.date)]
        return None if hits.empty else hits.iloc[0]["detail"]

    results, explanations = [], []
    for c in cases.itertuples():
        reason = why(c)
        if not c.both_in_file:
            results.append("Can't be checked")
            explanations.append("The two payments can't be matched in the file")
        else:
            results.append("Found" if reason else "Missed")
            explanations.append(reason or explain(c, result.config))
    cases["result"], cases["explanation"] = results, explanations
    cases["order"] = cases["result"].map({"Found": 0, "Missed": 1, "Can't be checked": 2})
    return cases.sort_values(["order", "amount"], ascending=[True, False], ignore_index=True).drop(columns="order")
