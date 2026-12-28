"""Bundled demo datasets and saving / loading precomputed results."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

import pandas as pd

from paysift.config import AnalysisConfig
from paysift.pipeline import AnalysisResult
from paysift.quality import CoverageWindow

ROOT = Path(__file__).resolve().parents[1]
DEMO_DIR = ROOT / "data" / "demo"
RESULTS_DIR = DEMO_DIR / "results"


@dataclass(frozen=True)
class DemoDataset:
    key: str
    title: str
    file: str
    mapping: dict
    source: str
    notes: str
    whole_file: bool = False        # use every month, without looking for incomplete ones
    known_duplicates: bool = False  # the city labels credits it got back for duplicate payments


DATASETS = {
    "chicago": DemoDataset(
        key="chicago",
        title="City of Chicago vendor payments",
        file="chicago_payments.parquet",
        mapping={"payment_id": "voucher_number", "vendor": "vendor_name", "amount": "amount",
                 "date": "check_date", "department": "department_name", "contract": "contract_number"},
        source="https://data.cityofchicago.org/Administration-Finance/Payments/s4vu-giwb",
        notes="Payment-level rows only (older years are rolled up per vendor and contract). The data "
              "quality step finds that detailed coverage is only complete from January 2025, so the "
              "analysis is restricted to that period. No invoice numbers are published.",
    ),
    "kansas_city": DemoDataset(
        key="kansas_city",
        title="Kansas City, MO vendor payments 2025",
        file="kansas_city_2025.parquet",
        # payment_no is the check / ACH number (the payment document); voucher is the AP voucher.
        # payment_amount is the line amount (the portal's description has the two amount columns
        # the wrong way round: sum_amount is the check total repeated on every line).
        mapping={"payment_id": "payment_no", "vendor": "vendor_name", "amount": "payment_amount",
                 "date": "payment_date", "department": "deptid_descr", "reference": "voucher",
                 "payment_method": "payment_method", "description": "account_descr"},
        source="https://data.kcmo.org/Finance/Vendor-Payments-Calendar-Year-2025/u8bc-eqh2",
        notes="Rows are distribution lines of a payment (one check can pay many vouchers and accounts). "
              "The portal describes payment_amount as the check total, but it is the line amount: "
              "sum_amount is the check total repeated on every line and adds up to about 17x the "
              "city's real spend. Most credit lines are pension-trustee wire netting and contract retainage "
              "inside payments that still net positive; these are treated as routine.",
    ),
    "corona": DemoDataset(
        key="corona",
        title="Corona, CA (known duplicates)",
        file="corona_payments.parquet",
        mapping={"vendor": "vendor", "amount": "amount", "date": "payment_date", "payment_id": "payment_id",
                 "invoice_number": "invoice_id", "department": "department", "description": "description"},
        source="https://corstat.coronaca.gov/d/mdmf-aswt",
        notes="Vendor payments with invoice numbers. The city labels some credits as money returned for a duplicate "
              "payment, so for those the right answer is known.",
        whole_file=True, known_duplicates=True,
    ),
    "camas": DemoDataset(
        key="camas",
        title="Camas, WA (known duplicates)",
        file="camas_payments.parquet",
        mapping={"vendor": "vendor_name", "amount": "amount", "date": "date", "payment_id": "check_number",
                 "invoice_number": "invoice_no", "department": "department", "description": "description"},
        source="https://cityofcamas.demo.socrata.com/d/y49c-bs9k",
        notes="Vendor payments with invoice numbers. The city labels some credits as money returned for a duplicate "
              "payment, so for those the right answer is known.",
        whole_file=True, known_duplicates=True,
    ),
    "synthetic": DemoDataset(
        key="synthetic",
        title="Synthetic ledger with planted problems",
        file="synthetic_payments.csv",
        mapping={"payment_id": "payment_id", "vendor": "vendor_name", "date": "payment_date",
                 "amount": "amount", "invoice_number": "invoice_number", "department": "department"},
        source="scripts/validate.py (seed 301)",
        notes="Made-up data with known problems planted in it, used to measure accuracy. "
              "See results/validation.md.",
        whole_file=True,
    ),
}


def load_raw(key: str) -> pd.DataFrame:
    ds = DATASETS[key]
    path = DEMO_DIR / ds.file
    raw = pd.read_parquet(path) if path.suffix == ".parquet" else pd.read_csv(path, dtype=str)
    if key == "kansas_city":  # parts of one wire are numbered WI5861733A, WI5861733B...: use the wire number
        raw["payment_no"] = raw["payment_no"].str.replace(r"^(WI\d+)[A-Z]$", r"\1", regex=True)
    if key == "chicago":  # "DV" marks a direct voucher: a payment with no contract number
        raw["contract_number"] = raw["contract_number"].replace("DV", None)
    return raw


# ------------------------------------------------------------------ persistence

FRAMES = ["payments", "data_quality", "exceptions", "vendor_ranking", "score_breakdown", "name_variants",
          "benford_digits", "benford_spikes", "monthly_rows"]


def save_result(result: AnalysisResult, folder: Path) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    for name in FRAMES:
        getattr(result, name).to_parquet(folder / f"{name}.parquet", index=False)
    cov = result.coverage
    meta = {
        "config": result.config.model_dump(),
        "mapping": result.mapping,
        "coverage": None if cov is None else {"start": str(cov.start), "end": str(cov.end),
                                              "excluded_rows": cov.excluded_rows, "low_months": cov.low_months},
        "window_applied": result.window_applied,
        "rows_in_file": result.rows_in_file,
        "rows_excluded": result.rows_excluded,
        "benford_mad": result.benford_mad,
        "benford_conformity": result.benford_conformity,
        "benford_n": result.benford_n,
        "timings": result.timings,
    }
    (folder / "meta.json").write_text(json.dumps(meta, indent=2))


def load_result(folder: Path) -> AnalysisResult:
    meta = json.loads((folder / "meta.json").read_text())
    frames = {name: pd.read_parquet(folder / f"{name}.parquet") for name in FRAMES}
    cov = meta["coverage"]
    coverage = None if cov is None else CoverageWindow(
        pd.Timestamp(cov["start"]), pd.Timestamp(cov["end"]), cov["excluded_rows"], cov["low_months"])
    return AnalysisResult(
        config=AnalysisConfig(**meta["config"]), mapping=meta["mapping"], coverage=coverage,
        window_applied=meta["window_applied"], rows_in_file=meta["rows_in_file"],
        rows_excluded=meta["rows_excluded"], benford_mad=meta["benford_mad"],
        benford_conformity=meta["benford_conformity"], benford_n=meta["benford_n"],
        timings=meta["timings"], **frames,
    )
