"""Synthetic payments with planted anomalies, used to validate the tests.

The normal background is built to look like a real payables ledger:
* vendors paid at different frequencies and typical sizes (log-normal),
* some vendors with fixed recurring charges (rent, subscriptions),
* weekday-only processing (no weekends or US federal holidays),
* sequential invoice numbers per vendor.

Known anomalies are then planted, mostly on a set of 40 "risky" vendors, and
every planted row is labelled, so precision and recall can be measured
exactly. Everything is driven by a seed, so the data and scores are
reproducible.
"""

from __future__ import annotations

import numpy as np
import pandas as pd
from pandas.tseries.holiday import USFederalHolidayCalendar
from rapidfuzz import fuzz

from paysift.vendors import normalize_vendor

FIRST = ["Apex", "Summit", "Lakeshore", "Northfield", "Bluewater", "Granite", "Pioneer", "Redwood",
         "Silverline", "Harbor", "Keystone", "Meridian", "Oakridge", "Prairie", "Quantum", "Riverside",
         "Sterling", "Trident", "Union", "Vantage", "Westgate", "Crescent", "Evergreen", "Falcon",
         "Horizon", "Ironwood", "Juniper", "Liberty", "Midway", "Northstar", "Orchard", "Patriot",
         "Beacon", "Cardinal", "Delta", "Eastside", "Frontier", "Gateway", "Highland", "Lincoln"]
SECOND = ["Supply", "Logistics", "Consulting", "Medical", "Builders", "Electric", "Plumbing",
          "Analytics", "Staffing", "Paving", "Uniforms", "Printing", "Security", "Catering",
          "Engineering", "Legal Services", "Fleet Services", "Software", "Janitorial", "Roofing",
          "Laboratories", "Office Products", "Landscaping", "Towing", "Insurance Brokers"]
SUFFIX = ["Inc", "LLC", "Co.", "Corp", "", "Inc.", "Group", "Partners"]
DEPTS = ["Claims Operations", "Facilities", "IT", "Finance", "HR", "Legal", "Marketing", "Underwriting"]
METHODS = ["ACH", "ACH", "ACH", "CHECK", "WIRE"]

ROW_LABELS = ["duplicate_exact", "duplicate_near", "split_payment", "just_below_threshold",
              "vendor_outlier", "new_vendor_large", "round_amount", "weekend_holiday", "negative_amount"]
VENDOR_LABELS = ["benford_vendor", "name_variant"]


def business_days(start: str, end: str) -> pd.DatetimeIndex:
    days = pd.bdate_range(start, end)
    return days[~days.isin(USFederalHolidayCalendar().holidays(start, end))]


def _vendor_names(rng: np.random.Generator, n: int) -> list[str]:
    """Distinct names, none similar enough to trip the name-variant test by accident."""
    names, keys = [], []
    combos = [(a, b) for a in FIRST for b in SECOND]
    rng.shuffle(combos)
    for a, b in combos:
        name = f"{a} {b} {rng.choice(SUFFIX)}".strip()
        key = normalize_vendor(name)
        if key in keys or any(fuzz.token_sort_ratio(key, k) >= 85 for k in keys):
            continue
        names.append(name)
        keys.append(key)
        if len(names) == n:
            break
    return names


def typo(name: str, rng: np.random.Generator) -> str:
    """A believable duplicate vendor record: dropped letter, plural, or swapped letters."""
    words = name.split()
    i = int(np.argmax([len(w) for w in words]))  # alter the longest word
    w = words[i]
    kind = int(rng.integers(3))
    if kind == 0:
        j = int(rng.integers(1, len(w) - 1))
        w = w[:j] + w[j + 1:]
    elif kind == 1:
        w = w[:-1] if w.endswith("s") else w + "s"
    else:
        j = int(rng.integers(1, len(w) - 2))
        w = w[:j] + w[j + 1] + w[j] + w[j + 2:]
    words[i] = w
    return " ".join(words)


def rekey(invoice: str, rng: np.random.Generator) -> str:
    """Re-typed invoice number that normalises to the same key ('ABC-01234' -> 'ABC1234')."""
    prefix, num = invoice.split("-")
    return [f"{prefix}{num}", f"{prefix}-{int(num)}", f"{prefix.lower()} {num}", f"{prefix}/{num}"][
        int(rng.integers(4))]


def generate(
    seed: int = 42,
    n_vendors: int = 500,
    start: str = "2024-01-01",
    end: str = "2025-12-31",
    threshold: float = 10_000,
) -> tuple[pd.DataFrame, dict[str, set[str]]]:
    """Return (payments, planted_vendors).

    payments has an `anomaly` column ('' for normal rows) that must be dropped
    before analysis. planted_vendors maps each vendor key with a planted
    anomaly to the set of anomaly types planted on it.
    """
    rng = np.random.default_rng(seed)
    bdays = business_days(start, end)
    names = _vendor_names(rng, n_vendors + 14)
    base_names, spare = names[:n_vendors], names[n_vendors:]
    info: dict[str, dict] = {}

    # ---- normal background ------------------------------------------------
    rows = []
    months = pd.date_range(start, end, freq="MS")
    for v in base_names:
        info[v] = {"dept": str(rng.choice(DEPTS)), "prefix": "".join(c for c in v.upper() if c.isalpha())[:3]}
        median = float(np.clip(rng.lognormal(np.log(1500), 1.1), 40, 60_000))
        if rng.random() < 0.15:  # fixed monthly charge
            fixed = float(round(median, -1) + rng.choice([0, 0.5, 0.99]))
            for m in months:
                rows.append({"vendor": v, "date": bdays[bdays >= m][int(rng.integers(0, 3))], "amount": fixed})
            continue
        n = max(3, int(rng.poisson(max(0.3, rng.lognormal(np.log(3), 0.8)) * len(months))))
        sigma = 1.4 if rng.random() < 0.25 else 0.45  # a quarter of vendors span orders of magnitude
        for d, a in zip(rng.choice(bdays, size=n), median * rng.lognormal(0, sigma, size=n)):
            rows.append({"vendor": v, "date": pd.Timestamp(d), "amount": round(float(a), 2)})
    df = pd.DataFrame(rows)
    df["anomaly"] = ""
    df["src"] = -1  # for duplicates: index of the original row

    counts = df["vendor"].value_counts()
    varied = df.groupby("vendor")["amount"].nunique()
    eligible = sorted(v for v in base_names if counts[v] >= 15 and varied[v] > 1)
    risky = [str(v) for v in rng.choice(eligible, size=40, replace=False)]
    planted: dict[str, set[str]] = {}

    def mark(v: str, label: str):
        planted.setdefault(v, set()).add(label)

    sources: set[int] = set()  # rows that have a planted duplicate: never altered afterwards

    def sample_rows(vendors, k, lo=0.0, hi=np.inf):
        c = df[df["vendor"].isin(vendors) & (df["anomaly"] == "") & (df["amount"] >= lo) & (df["amount"] < hi)
               & ~df.index.isin(list(sources))]
        return c.sample(n=min(k, len(c)), random_state=int(rng.integers(1_000_000_000)))

    new = []

    # 1. exact duplicates: same vendor, amount, date and invoice
    for idx, r in sample_rows(risky[:12], 30, 200, threshold * 0.25).iterrows():
        new.append({"vendor": r["vendor"], "date": r["date"], "amount": r["amount"],
                    "anomaly": "duplicate_exact", "src": idx})
        sources.add(idx)
        mark(r["vendor"], "duplicate_exact")

    # 2. near duplicates: same amount 2-13 days later, invoice number re-typed
    for idx, r in sample_rows(risky[8:20], 30, 1_000, threshold * 0.25).iterrows():
        later = bdays[(bdays > r["date"] + pd.Timedelta(days=1)) & (bdays <= r["date"] + pd.Timedelta(days=13))]
        if len(later):
            new.append({"vendor": r["vendor"], "date": pd.Timestamp(rng.choice(later)), "amount": r["amount"],
                        "anomaly": "duplicate_near", "src": idx})
            sources.add(idx)
            mark(r["vendor"], "duplicate_near")

    # 3. split payments: a purchase over the limit paid as 2-3 parts under it
    for v in rng.choice(risky[15:30], size=25):
        parts = int(rng.integers(2, 4))
        total = rng.uniform(1.1, 0.85 * parts) * threshold
        amounts = np.round(total / parts * rng.uniform(0.93, 1.07, parts), 2)
        if amounts.max() >= 0.9 * threshold or amounts.min() < 0.3 * threshold:
            continue
        d0 = pd.Timestamp(rng.choice(bdays[:-10]))
        window = bdays[(bdays >= d0) & (bdays <= d0 + pd.Timedelta(days=5))]
        for a in amounts:
            new.append({"vendor": str(v), "date": pd.Timestamp(rng.choice(window)), "amount": float(a),
                        "anomaly": "split_payment"})
        mark(str(v), "split_payment")

    # 4. amounts just below the limit
    for v in rng.choice(risky[25:33], size=25):
        new.append({"vendor": str(v), "date": pd.Timestamp(rng.choice(bdays)),
                    "amount": round(float(rng.uniform(0.955, 0.999) * threshold), 2),
                    "anomaly": "just_below_threshold"})
        mark(str(v), "just_below_threshold")

    # 5. outliers: 20-60x the vendor's typical payment
    for v in rng.choice(risky[30:40], size=25):
        med = df.loc[df["vendor"] == v, "amount"].median()
        amt = max(med * rng.uniform(20, 60), 1_500) + rng.uniform(1, 99)
        new.append({"vendor": str(v), "date": pd.Timestamp(rng.choice(bdays)), "amount": round(float(amt), 2),
                    "anomaly": "vendor_outlier"})
        mark(str(v), "vendor_outlier")

    # 6. large round amounts
    for v in rng.choice(risky, size=30):
        new.append({"vendor": str(v), "date": pd.Timestamp(rng.choice(bdays)),
                    "amount": float(rng.integers(5, 60) * 1_000), "anomaly": "round_amount"})
        mark(str(v), "round_amount")

    # 7. weekend payments (normal processing never runs on weekends here)
    all_days = pd.date_range(start, end)
    weekends = all_days[all_days.day_of_week >= 5]
    for idx, r in sample_rows(risky, 25, 0, threshold * 0.25).iterrows():
        df.loc[idx, ["date", "anomaly"]] = [pd.Timestamp(rng.choice(weekends)), "weekend_holiday"]
        mark(r["vendor"], "weekend_holiday")

    # 8a. routine reversals of an earlier payment (normal: not labelled)
    for idx, r in sample_rows(base_names, 20, 100).iterrows():
        later = bdays[(bdays > r["date"]) & (bdays <= r["date"] + pd.Timedelta(days=30))]
        if len(later):
            new.append({"vendor": r["vendor"], "date": pd.Timestamp(rng.choice(later)), "amount": -r["amount"],
                        "anomaly": ""})
    # 8b. credits that match no payment (planted)
    for v in rng.choice(base_names, size=20):
        new.append({"vendor": str(v), "date": pd.Timestamp(rng.choice(bdays)),
                    "amount": -round(float(rng.uniform(100, 5_000)), 2), "anomaly": "negative_amount"})

    # 9. new vendors whose first payment is large
    for v in spare[:10]:
        info[v] = {"dept": str(rng.choice(DEPTS)), "prefix": "".join(c for c in v.upper() if c.isalpha())[:3]}
        candidates = bdays[(bdays > pd.Timestamp(start) + pd.Timedelta(days=150))][:-60]
        first = pd.Timestamp(rng.choice(candidates))
        new.append({"vendor": v, "date": first, "amount": round(float(rng.uniform(40_000, 150_000)), 2),
                    "anomaly": "new_vendor_large"})
        for d in rng.choice(bdays[bdays > first], size=int(rng.integers(3, 8))):
            new.append({"vendor": v, "date": pd.Timestamp(d),
                        "amount": round(float(2_000 * rng.lognormal(0, 0.4)), 2), "anomaly": ""})
        mark(v, "new_vendor_large")

    # 10. vendors with invented amounts (leading digit uniform 1-9) -> Benford
    for v in spare[10:14]:
        info[v] = {"dept": str(rng.choice(DEPTS)), "prefix": "".join(c for c in v.upper() if c.isalpha())[:3]}
        for _ in range(80):
            amt = (rng.integers(1, 10) + rng.random()) * 10 ** int(rng.integers(2, 5))
            new.append({"vendor": v, "date": pd.Timestamp(rng.choice(bdays)), "amount": round(float(amt), 2),
                        "anomaly": ""})
        mark(v, "benford_vendor")

    df = pd.concat([df, pd.DataFrame(new)], ignore_index=True)
    df["anomaly"] = df["anomaly"].fillna("")
    df["src"] = df["src"].fillna(-1).astype(int)

    # ---- invoice numbers: sequential per vendor in date order -------------
    seq = {v: int(rng.integers(1000, 9000)) for v in df["vendor"].unique()}
    order = df.sort_values(["date"], kind="stable").index
    inv = pd.Series(index=df.index, dtype=object)
    for i in order:
        if df.at[i, "src"] >= 0:
            continue
        v = df.at[i, "vendor"]
        seq[v] += 1
        inv[i] = f"{info[v]['prefix']}-{seq[v]:05d}"
    for i in df.index[df["src"] >= 0]:
        original = inv[df.at[i, "src"]]
        inv[i] = original if df.at[i, "anomaly"] == "duplicate_exact" else rekey(original, rng)
    df["invoice_number"] = inv

    # 11. vendor master duplicates: move 20-40% of payments to a misspelt name
    for v in risky[:12]:
        variant = typo(v, rng)
        if normalize_vendor(variant) == normalize_vendor(v):
            continue
        movable = (df["vendor"] == v) & (df["anomaly"] == "") & (df["src"] < 0) & ~df.index.isin(list(sources))
        idx = df[movable].sample(frac=float(rng.uniform(0.2, 0.4)),
                                           random_state=int(rng.integers(1_000_000_000))).index
        df.loc[idx, "vendor"] = variant
        info[variant] = info[v]
        mark(v, "name_variant")
        mark(variant, "name_variant")

    # ---- finishing fields ---------------------------------------------------
    df = df.sort_values(["date", "src", "vendor"], kind="stable").reset_index(drop=True)
    df.insert(0, "payment_id", [f"PV{1_000_000 + i}" for i in range(len(df))])
    df["department"] = df["vendor"].map(lambda v: info[v]["dept"])
    df["payment_method"] = rng.choice(METHODS, size=len(df))
    df["date"] = df["date"].dt.strftime("%Y-%m-%d")
    out = df.rename(columns={"vendor": "vendor_name", "date": "payment_date"})
    out = out[["payment_id", "vendor_name", "payment_date", "amount", "invoice_number", "department",
               "payment_method", "anomaly"]]
    planted_keys = {normalize_vendor(v): labels for v, labels in planted.items()}
    return out, planted_keys
