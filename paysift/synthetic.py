"""A made-up payments ledger with known problems planted in it, to measure the tests.

Real payments have no answer key, so accuracy can only be measured on made-up data. The risk is
planting exactly what the rules look for and scoring 100%. Two things guard against that:

* Innocent look-alikes are part of the normal data: retainers in round amounts, two identical
  orders on one day, invoices paid in instalments, weekend call-outs, genuine new vendors,
  one-off large purchases, branches with similar names.
* Planted problems vary more than the rules allow for: some splits are spread over 10 days or are
  uneven, some repeat payments differ by a few dollars or come a month later, some invoice
  numbers are mistyped in ways the cleaning step cannot undo.

Everything follows from a seed. Seeds used for tuning and for scoring are kept apart
(see scripts/validate.py).
"""

from __future__ import annotations

import numpy as np
import pandas as pd
from pandas.tseries.holiday import USFederalHolidayCalendar

from paysift.vendors import normalize_vendor

FIRST = ["Apex", "Summit", "Lakeshore", "Northfield", "Bluewater", "Granite", "Pioneer", "Redwood", "Silverline",
         "Harbor", "Keystone", "Meridian", "Oakridge", "Prairie", "Quantum", "Riverside", "Sterling", "Trident",
         "Union", "Vantage", "Westgate", "Crescent", "Evergreen", "Falcon", "Horizon", "Ironwood", "Juniper",
         "Liberty", "Midway", "Northstar", "Orchard", "Patriot", "Beacon", "Cardinal", "Delta", "Eastside"]
SECOND = ["Supply", "Logistics", "Consulting", "Medical", "Builders", "Electric", "Plumbing", "Analytics", "Staffing",
          "Paving", "Uniforms", "Printing", "Security", "Catering", "Engineering", "Legal Services", "Software",
          "Janitorial", "Roofing", "Laboratories", "Office Products", "Landscaping", "Towing", "Insurance Brokers"]
SUFFIX = ["Inc", "LLC", "Co.", "Corp", "", "Group", "Partners"]
DEPTS = ["Claims Operations", "Facilities", "IT", "Finance", "HR", "Legal", "Marketing", "Underwriting"]

START, END = "2024-01-01", "2025-12-31"
LIMIT = 10_000


class _Ledger:
    """Collects payments. Each may be written to the file as several lines."""

    def __init__(self, rng):
        self.rng, self.rows, self.next_invoice = rng, [], {}

    def invoice(self, vendor: str) -> str:
        n = self.next_invoice.get(vendor, int(self.rng.integers(1000, 9000))) + 1
        self.next_invoice[vendor] = n
        return f"{''.join(c for c in vendor.upper() if c.isalpha())[:3]}-{n:05d}"

    def pay(self, vendor, date, amount, anomaly="", invoice=None) -> dict:
        row = {"vendor": vendor, "date": pd.Timestamp(date), "amount": round(float(amount), 2),
               "invoice": invoice or self.invoice(vendor), "anomaly": anomaly}
        self.rows.append(row)
        return row


def _misspell(name: str, rng) -> str:
    """A second record for the same vendor: a typo anywhere, or an abbreviated word."""
    if rng.random() < 0.3:
        words = name.split()
        i = int(rng.integers(len(words)))
        words[i] = words[i][:4] if len(words[i]) > 5 else words[i] + "s"
        return " ".join(words)
    i = int(rng.integers(0, len(name) - 1))
    return name[:i] + name[i + 1:] if rng.random() < 0.5 else name[:i] + name[i + 1] + name[i] + name[i + 2:]


def _retype(invoice: str, rng) -> str:
    """60%: a different format (can be cleaned). 40%: a real typing error (cannot)."""
    prefix, number = invoice.split("-")
    if rng.random() < 0.6:
        return [f"{prefix}{number}", f"{prefix}-{int(number)}", f"{prefix.lower()} {number}"][int(rng.integers(3))]
    digits = list(str(int(number)))
    i = int(rng.integers(len(digits) - 1))
    digits[i], digits[i + 1] = digits[i + 1], str((int(digits[i]) + 1) % 10)
    return f"{prefix}-{''.join(digits)}"


def generate(seed: int = 101, n_vendors: int = 500) -> tuple[pd.DataFrame, dict[str, set[str]]]:
    """Return (file lines with an `anomaly` label column, {vendor: planted problem types})."""
    rng = np.random.default_rng(seed)
    all_days = pd.date_range(START, END)
    workdays = pd.bdate_range(START, END)
    workdays = workdays[~workdays.isin(USFederalHolidayCalendar().holidays(START, END))]
    weekends = all_days[all_days.day_of_week >= 5]
    book = _Ledger(rng)

    def day(earliest=None, latest=None):
        ok = workdays[(workdays >= (earliest or workdays[0])) & (workdays <= (latest or workdays[-1]))]
        return pd.Timestamp(rng.choice(ok if len(ok) else workdays[-1:]))

    # ---- normal payments ---------------------------------------------------------
    pairs = [(a, b) for a in FIRST for b in SECOND]
    rng.shuffle(pairs)
    names = [f"{a} {b} {rng.choice(SUFFIX)}".strip() for a, b in pairs[:n_vendors + 12]]
    vendors, fake = names[:n_vendors], names[n_vendors:]
    vendors += [f"{v} {side}" for v in vendors[:8] for side in ("East", "West")]  # genuine branches
    typical = {}
    for v in vendors:
        typical[v] = float(np.clip(rng.lognormal(np.log(1500), 1.1), 40, 60_000))
        kind = rng.choice(["ordinary", "monthly", "retainer", "price list"], p=[0.77, 0.12, 0.05, 0.06])
        first = day(latest=pd.Timestamp("2025-09-01")) if rng.random() < 0.1 else workdays[0]  # some start later
        if kind in ("monthly", "retainer"):
            amount = round(typical[v], 2) if kind == "monthly" else 1000.0 * rng.integers(2, 20)
            for month in pd.date_range(first, END, freq="MS"):
                book.pay(v, day(month, month + pd.Timedelta(days=6)), amount)
            continue
        count = max(3, int(rng.poisson(max(0.3, rng.lognormal(np.log(3), 0.8)) * 24)))
        prices = np.round(typical[v] * rng.lognormal(0, 0.5, 25), 2)
        spread = 1.4 if rng.random() < 0.25 else 0.45
        weekend_worker = rng.random() < 0.03
        for _ in range(count):
            amount = rng.choice(prices) if kind == "price list" else typical[v] * rng.lognormal(0, spread)
            when = rng.choice(weekends) if weekend_worker and rng.random() < 0.1 else day(first)
            paid = book.pay(v, when, amount)
            luck = rng.random()
            if luck < 0.0008:                                    # two identical orders on one day
                book.pay(v, when, paid["amount"])
            elif luck < 0.0020:                                  # invoice paid in two instalments
                paid["amount"] = round(paid["amount"] / 2, 2)
                book.pay(v, day(paid["date"] + pd.Timedelta(days=10)), paid["amount"], invoice=paid["invoice"])
            elif luck < 0.0026:                                  # one-off large purchase
                paid["amount"] = round(paid["amount"] * rng.uniform(8, 30), 2)
            elif luck < 0.0032:                                  # rebate
                book.pay(v, day(paid["date"]), -rng.uniform(50, 2_000))
            elif luck < 0.0040:                                  # payment reversed later
                book.pay(v, day(paid["date"], paid["date"] + pd.Timedelta(days=40)), -paid["amount"])

    # ---- planted problems ----------------------------------------------------------
    # Half fall on 40 problem vendors, half on anyone.
    planted: dict[str, set[str]] = {}
    paid_often = pd.Series([r["vendor"] for r in book.rows]).value_counts()
    regular = sorted(paid_often.index[paid_often >= 10])
    problem = [str(v) for v in rng.choice(regular, 40, replace=False)]
    history = {v: [r for r in book.rows if r["vendor"] == v and r["amount"] > 200] for v in regular}

    def pick() -> str:
        return str(rng.choice(problem if rng.random() < 0.5 else regular))

    def mark(vendor, problem_type):
        planted.setdefault(normalize_vendor(vendor), set()).add(problem_type)

    def copy_of_payment():
        while True:
            v = pick()
            if history[v]:
                return v, history[v][int(rng.integers(len(history[v])))]

    for _ in range(30):                                          # paid twice on the same day
        v, original = copy_of_payment()
        number = original["invoice"] if rng.random() < 0.6 else _retype(original["invoice"], rng)
        book.pay(v, original["date"], original["amount"], "duplicate_exact", number)
        mark(v, "duplicate_exact")
    for _ in range(40):                                          # paid again 1-30 days later
        v, original = copy_of_payment()
        amount = original["amount"] * (1 if rng.random() < 0.8 else rng.uniform(0.97, 1.03))
        when = day(original["date"] + pd.Timedelta(days=1), original["date"] + pd.Timedelta(days=30))
        book.pay(v, when, amount, "duplicate_near", _retype(original["invoice"], rng))
        mark(v, "duplicate_near")
    for _ in range(35):                                          # one purchase split into 2-4 parts
        v, parts = pick(), int(rng.integers(2, 5))
        shares = rng.dirichlet(np.full(parts, 12.0))
        amounts = np.minimum(shares * rng.uniform(1.05, 0.8 * parts) * LIMIT, LIMIT - 1)
        start, spread = day(latest=workdays[-15]), int(rng.choice([0, 3, 10]))
        for amount in amounts:
            book.pay(v, day(start, start + pd.Timedelta(days=spread)), amount, "split_payment")
        mark(v, "split_payment")
    for v in [pick() for _ in range(12)]:                        # 1-4 amounts just under the limit
        for _ in range(int(rng.integers(1, 5))):
            book.pay(v, day(), rng.uniform(0.92, 0.999) * LIMIT, "just_below_threshold")
        mark(v, "just_below_threshold")
    for _ in range(30):                                          # 5 to 60 times the usual amount
        v = pick()
        usual = np.median([r["amount"] for r in history[v]] or [500])
        book.pay(v, day(), usual * rng.uniform(5, 60), "vendor_outlier")
        mark(v, "vendor_outlier")
    for _ in range(30):                                          # made-up round amounts
        v = pick()
        book.pay(v, day(), rng.choice([500, 1000]) * rng.integers(5, 60), "round_amount")
        mark(v, "round_amount")
    for _ in range(25):                                          # pushed through on a weekend
        v = pick()
        usual = np.median([r["amount"] for r in history[v]] or [500])
        book.pay(v, rng.choice(weekends), usual * rng.lognormal(0, 0.4), "weekend_holiday")
        mark(v, "weekend_holiday")
    for _ in range(20):                                          # refund that matches nothing
        v = pick()
        book.pay(v, day(), -rng.uniform(100, 5_000), "negative_amount")
        mark(v, "negative_amount")
    for v in fake:                                               # fake vendor, straight in with a large payment
        first = day(pd.Timestamp("2024-04-01"), pd.Timestamp("2025-10-01"))
        book.pay(v, first, rng.lognormal(np.log(25_000), 0.8), "new_vendor_large")
        for _ in range(int(rng.integers(1, 6))):
            book.pay(v, day(first), rng.lognormal(np.log(3_000), 0.6))
        mark(v, "new_vendor_large")

    df = pd.DataFrame(book.rows)
    for v in rng.choice(regular, 15, replace=False):             # vendor recorded twice
        second_name = _misspell(str(v), rng)
        if normalize_vendor(second_name) == normalize_vendor(str(v)):
            continue
        moved = df.index[(df["vendor"] == v) & (df["anomaly"] == "")]
        df.loc[rng.choice(moved, max(1, len(moved) // 4), replace=False), "vendor"] = second_name
        mark(str(v), "name_variant")
        mark(second_name, "name_variant")
        kept = df[(df["vendor"] == v) & (df["anomaly"] == "") & (df["amount"] > 200)]
        if len(kept) and rng.random() < 0.8:                     # and one bill paid to both records
            bill = kept.iloc[int(rng.integers(len(kept)))].to_dict()
            bill.update(vendor=second_name, anomaly="duplicate_lookalike", invoice=_retype(bill["invoice"], rng),
                        date=day(bill["date"], bill["date"] + pd.Timedelta(days=35)))
            df = pd.concat([df, pd.DataFrame([bill])], ignore_index=True)
            mark(second_name, "duplicate_lookalike")

    # ---- write as a file: a quarter of payments have several lines ------------------
    df = df.sort_values(["date", "vendor"], kind="stable").reset_index(drop=True)
    df["payment_id"] = [f"PV{1_000_000 + i}" for i in range(len(df))]
    df["department"] = rng.choice(DEPTS, len(df))
    lines = []
    for row in df.to_dict(orient="records"):
        n = int(rng.integers(2, 5)) if rng.random() < 0.25 and row["amount"] > 100 else 1
        cuts = np.round(rng.dirichlet(np.ones(n) * 3) * row["amount"], 2)
        cuts[-1] = round(row["amount"] - cuts[:-1].sum(), 2)
        lines += [{**row, "amount": c} for c in cuts]
    out = pd.DataFrame(lines)
    out["date"] = out["date"].dt.strftime("%Y-%m-%d")
    out = out.rename(columns={"vendor": "vendor_name", "date": "payment_date", "invoice": "invoice_number"})
    return out[["payment_id", "vendor_name", "payment_date", "amount", "invoice_number", "department",
                "anomaly"]], planted
