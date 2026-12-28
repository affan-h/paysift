"""Check PaySift against duplicate payments that cities confirmed themselves.

    python scripts/check_real_duplicates.py

When a vendor is paid twice and gives the money back, some cities describe the credit in their
open data, for example "CREDIT FOR DUPLICATE PAYMENT". Each credit like that is a confirmed duplicate, so the
question is: did PaySift flag that payment, using only the payments made before the credit?

The near-duplicate rule was improved after looking at what it missed in Corona and Camas, so those two are no
longer a fair exam. Baton Rouge was only scored once the rules were final. Its file goes to data/raw (not in the repo).
Writes results/real_duplicates.md, .json and .csv (one row per confirmed duplicate, shown in the app).
"""

from __future__ import annotations

import io
import json
import re
import sys
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import pandas as pd  # noqa: E402

from paysift import AnalysisConfig, run_analysis  # noqa: E402
from paysift.demo import DATASETS, load_raw  # noqa: E402

RAW = ROOT / "data" / "raw"
BATON_ROUGE = ("data.brla.gov", "7qhq-wwsg",
               {"vendor": "vendor_name", "amount": "line_item_amount", "date": "check_date",
                "payment_id": "check_number", "invoice_number": "invoice_number", "description": "line_item_desc"})
CITIES = {"Corona, CA": "corona", "Camas, WA": "camas", "Baton Rouge, LA": None}  # city: demo dataset, if bundled
UNSEEN = "Baton Rouge, LA"  # not used to choose any rule
CONFIRMED = re.compile(r"DUP(?:LICATE|L)?\.? *(?:PAY|PMT|PYMT|INV|CHECK|CK)|PAID TWICE|PD TWICE|"
                       r"DOUBLE *(?:PAY|PMT|PD|PAID)", re.I)
DUPLICATE_TESTS = ["duplicate_exact", "duplicate_invoice", "duplicate_near", "duplicate_lookalike"]


def download(domain: str, dataset: str, columns: list[str]) -> pd.DataFrame:
    path = RAW / f"{dataset}.parquet"
    if path.exists():
        return pd.read_parquet(path)
    base = f"https://{domain}/resource/{dataset}"
    with urllib.request.urlopen(f"{base}.csv?$select=count(*)", timeout=60) as r:
        rows = int(re.search(r"\d+", r.read().decode().split("\n")[1]).group())

    def page(offset: int) -> pd.DataFrame:
        query = urllib.parse.urlencode({"$select": ",".join(columns), "$order": ":id", "$limit": 50_000, "$offset": offset})
        with urllib.request.urlopen(f"{base}.csv?{query}", timeout=180) as r:
            return pd.read_csv(io.BytesIO(r.read()), dtype=str)

    with ThreadPoolExecutor(3) as pool:
        data = pd.concat(pool.map(page, range(0, rows, 50_000)), ignore_index=True)
    RAW.mkdir(parents=True, exist_ok=True)
    data.to_parquet(path)
    return data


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


def explain(c) -> str:
    """Why a confirmed duplicate was not found, in words."""
    cfg = AnalysisConfig()
    reasons = []
    if c.days_billed >= cfg.standing_price_days:
        reasons.append("The vendor bills this amount regularly")
    if c.amount < cfg.near_duplicate_min:
        reasons.append(f"Under ${cfg.near_duplicate_min:,.0f}")
    return ". ".join(reasons) or f"More than {cfg.near_duplicate_days} days apart"


def check(city: str) -> dict:
    if CITIES[city]:
        raw, mapping = load_raw(CITIES[city]), DATASETS[CITIES[city]].mapping
    else:
        domain, dataset, mapping = BATON_ROUGE
        raw = download(domain, dataset, list(mapping.values()))
    result = run_analysis(raw, mapping, restrict_to_coverage=False)
    credits = confirmed_duplicates(result, raw, mapping)
    flags = result.exceptions[result.exceptions["test"].isin(DUPLICATE_TESTS)]

    def why(c) -> str | None:
        """PaySift's reason for flagging this payment before the credit, or None if it did not."""
        hits = flags[(flags["vendor"] == c.vendor) & ((flags["amount"] - c.amount).abs() < 0.01)
                     & flags["date"].between(c.date - pd.DateOffset(years=2), c.date)]
        return None if hits.empty else hits.iloc[0]["detail"]

    credits["why"] = [why(c) for c in credits.itertuples()]
    credits["found"] = credits["why"].notna()
    return {"city": city, "payments": len(result.payments), "duplicate_flags": flags["row_id"].nunique(),
            "credits": credits}


def main() -> None:
    runs = [check(c) for c in CITIES]
    cases = pd.concat([r["credits"].assign(city=r["city"]) for r in runs], ignore_index=True)
    cases["result"] = cases["found"].map({True: "Found", False: "Missed"}).where(cases["both_in_file"], "Can't be checked")
    cases["explanation"] = [c.why if c.result == "Found" else explain(c) if c.result == "Missed"
                            else "The two payments can't be matched in the file" for c in cases.itertuples()]
    cases["order"] = cases["result"].map({"Found": 0, "Missed": 1, "Can't be checked": 2})
    cases = cases.sort_values(["city", "order", "amount"], ascending=[True, True, False])
    cases[["city", "result", "vendor", "amount", "date", "text", "explanation"]].to_csv(
        ROOT / "results" / "real_duplicates.csv", index=False)
    rows = []
    for r in runs:
        c = r["credits"]
        both = c[c["both_in_file"]]
        rows.append((r["city"], r["payments"], len(c), len(both), int(both["found"].sum()), r["duplicate_flags"]))
    total = pd.DataFrame(rows, columns=["city", "payments", "confirmed", "both", "found", "flagged"])
    unseen = total[total["city"] == UNSEEN].iloc[0]
    s = total[total["city"] != UNSEEN].sum(numeric_only=True)
    table = "\n".join(f"| {r.city} | {r.payments:,} | {r.confirmed} | {r.both} | {r.found} | {r.flagged:,} |"
                      for r in total.itertuples())
    text = f"""# Duplicates that cities confirmed themselves

Generated by `scripts/check_real_duplicates.py`.

**In Corona and Camas, PaySift found {s.found} of the {s.both} confirmed duplicates where both payments are in the
file ({s.found / s.both:.0%}).** The rules before this check found 12. I improved the near-duplicate rule after
seeing what it missed in these two cities, so this is not an independent score.

**In {UNSEEN}, which was not used to choose any rule, it found {unseen.found} of {unseen.both}.** That is a good sign, but
far too few to prove anything.

| City | Payments | Confirmed duplicates | Both payments in the file | Found | Payments flagged as duplicates |
|---|---:|---:|---:|---:|---:|
{table}
| Corona and Camas together | {s.payments:,} | {s.confirmed} | {s.both} | {s.found} | {s.flagged:,} |

How to read this:

- A confirmed duplicate is a credit the city described as a duplicate or double payment.
- "Both payments in the file" means the file has two or more payments of that amount to that vendor in the two
  years before the credit. For some vendors these can be ordinary regular bills, so a few may be wrong matches.
- For the others, the two payments can't be matched in the file, for example when one was made by card.
- Most of the missed ones were more than 30 days apart, under $250, or for an amount the vendor bills regularly.
- It measures how many known duplicates are found. It can't show how many of the other flags are wrong, because
  nobody has checked them.
- It is a small sample, and it only includes duplicates that somebody noticed and got back.
"""
    (ROOT / "results" / "real_duplicates.md").write_text(text)
    (ROOT / "results" / "real_duplicates.json").write_text(json.dumps(
        {k: int(v) for k, v in s.items()} | {"cities": total.to_dict(orient="records")}, indent=2, default=int))
    print(text)


if __name__ == "__main__":
    main()
