"""Download fresh copies of the two public datasets. You do not need this to reproduce the results.

    python scripts/fetch_data.py                      saves to data/raw/ only
    python scripts/fetch_data.py --replace-snapshot   also replaces the snapshot in data/demo/

The published results come from the snapshot in data/demo/ (4 Dec 2026). New downloads differ:
Chicago adds payments daily and replaces contract payments older than two years with summaries.

1. City of Chicago "Payments" (data.cityofchicago.org, dataset s4vu-giwb).
   Older records are rolled up per vendor and contract and their check_date is
   only a year ("2019"). Only rows with a full MM/DD/YYYY date are individual
   payments, so only those are kept.

2. Kansas City, MO "Vendor Payments Calendar Year 2025" (data.kcmo.org,
   dataset u8bc-eqh2). Note: the portal's description says payment_amount is
   the check total, but in the data it is the line amount and sum_amount is
   the check total repeated on every line (sum_amount adds up to ~17x the
   city's spend). PaySift's data quality step detects this.

Both are public open data. Snapshots are saved as Parquet with the original
column names, so the app demonstrates the column mapping step on real files.
"""

from __future__ import annotations

import sys
import urllib.request
from datetime import date
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data" / "raw"
DEMO = ROOT / "data" / "demo"

CHICAGO = ("https://data.cityofchicago.org/resource/s4vu-giwb.csv"
           "?$where=length(check_date)=10&$limit=2000000")
KCMO = "https://data.kcmo.org/resource/u8bc-eqh2.csv?$limit=2000000"


def download(url: str, dest: Path) -> pd.DataFrame:
    if dest.exists():
        print(f"using cached {dest.relative_to(ROOT)}")
    else:
        print(f"downloading {url}")
        req = urllib.request.Request(url.replace("$", "%24"), headers={"User-Agent": "paysift-data-fetch"})
        with urllib.request.urlopen(req, timeout=600) as r:
            dest.write_bytes(r.read())
    return pd.read_csv(dest, dtype=str)


def main(replace_snapshot: bool = False) -> None:
    RAW.mkdir(parents=True, exist_ok=True)
    out = DEMO if replace_snapshot else RAW
    stamp = date.today().isoformat()

    chi = download(CHICAGO, RAW / "chicago_payments.csv")
    chi = chi[["voucher_number", "amount", "check_date", "department_name", "contract_number", "vendor_name"]]
    chi.to_parquet(out / "chicago_payments.parquet", index=False)
    print(f"Chicago: {len(chi):,} payment-level rows")

    kc = download(KCMO, RAW / "kcmo_2025.csv")
    kc["payment_date"] = kc["payment_date"].str[:10]
    kc.to_parquet(out / "kansas_city_2025.parquet", index=False)
    print(f"Kansas City: {len(kc):,} rows")

    (out / "SNAPSHOT.txt").write_text(
        f"Snapshots downloaded {stamp}.\n"
        "chicago_payments.parquet: City of Chicago Payments (s4vu-giwb), payment-level rows only.\n"
        "kansas_city_2025.parquet: Kansas City MO Vendor Payments Calendar Year 2025 (u8bc-eqh2).\n"
    )


if __name__ == "__main__":
    main("--replace-snapshot" in sys.argv)
