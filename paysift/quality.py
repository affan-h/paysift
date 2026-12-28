"""Data quality checks that run before any analysis.

An exception list is only as good as the data under it, so this step answers:
can the file be trusted, which rows are unusable, and which period is
actually complete?
"""

from __future__ import annotations

from dataclasses import dataclass

import pandas as pd

from paysift.mapping import ParseReport

PASS, INFO, WARN, FAIL = "pass", "info", "warn", "fail"


@dataclass
class DQCheck:
    check: str
    status: str
    count: int
    pct: float
    detail: str


@dataclass
class CoverageWindow:
    start: pd.Timestamp
    end: pd.Timestamp
    excluded_rows: int
    low_months: list[str]


def is_cancelled(status: pd.Series) -> pd.Series:
    """True where the status says the payment was void, cancelled, stopped or reversed."""
    s = status.astype("string").str.upper().str.strip()
    return (s.str.contains(r"\b(?:VOID|CANCEL|STOPPED|REVERS)", regex=True) | (s == "V")).fillna(False).astype(bool)


def monthly_counts(df: pd.DataFrame) -> pd.Series:
    d = df["date"].dropna()
    if d.empty:
        return pd.Series(dtype=int)
    counts = d.dt.to_period("M").value_counts().sort_index()
    full = pd.period_range(counts.index.min(), counts.index.max(), freq="M")
    return counts.reindex(full, fill_value=0)


def find_coverage_window(df: pd.DataFrame, min_share: float = 0.5, max_quiet: int = 3) -> CoverageWindow | None:
    """Find the longest run of months whose volume looks complete.

    A month is 'low coverage' if it has fewer than `min_share` x the 90th
    percentile monthly row count. Public extracts often mix detailed and
    summarised periods, or end mid-month; this keeps those out of the
    comparison so they do not distort the tests. Up to `max_quiet` low months in
    a row inside the run are kept: a slow January is normal, a missing year is not.
    """
    m = monthly_counts(df)
    if len(m) < 3:
        return None
    ok = m >= min_share * m.quantile(0.9)
    full = [i for i, flag in enumerate(ok) if flag]
    runs = [[full[0], full[0]]]
    for i in full[1:]:
        if i - runs[-1][1] - 1 <= max_quiet:
            runs[-1][1] = i
        else:
            runs.append([i, i])
    best = max(runs, key=lambda r: r[1] - r[0])
    start = m.index[best[0]].start_time
    end = m.index[best[1]].end_time.normalize()
    inside = df["date"].between(start, end)
    low = [str(p) for p, f in ok.items() if not f]
    return CoverageWindow(start, end, int((~inside & df["date"].notna()).sum()), low)


def run_quality_checks(
    std: pd.DataFrame,
    report: ParseReport,
    raw_duplicate_rows: int = 0,
    today: pd.Timestamp | None = None,
) -> list[DQCheck]:
    n = max(len(std), 1)
    today = today or pd.Timestamp.today().normalize()
    checks: list[DQCheck] = []

    def add(check, status, count, detail):
        checks.append(DQCheck(check, status, int(count), round(100 * count / n, 2), detail))

    unusable = std["vendor_raw"].isna() | std["amount"].isna() | std["date"].isna()
    status = FAIL if unusable.mean() > 0.5 else WARN if unusable.any() else PASS
    add("Unusable rows (missing vendor, amount or date)", status, unusable.sum(),
        f"{report.missing_vendor} missing vendor, {report.unparsed_amount} unparseable amounts, "
        f"{report.unparsed_date} unparseable dates. These rows are excluded from the tests.")

    add("Date format", WARN if report.date_ambiguous else PASS, 0,
        f"Detected format {report.date_format}."
        + (" Day and month are ambiguous (e.g. 03/04): confirm the format." if report.date_ambiguous else ""))

    future = std["date"] > today
    add("Future-dated payments", WARN if future.any() else PASS, future.sum(),
        "Payment dates after today usually mean a data entry or extract problem.")
    old = std["date"] < pd.Timestamp("1990-01-01")
    add("Implausibly old dates", WARN if old.any() else PASS, old.sum(), "Dates before 1990.")

    zero = std["amount"] == 0
    add("Zero amounts", WARN if zero.mean() > 0.01 else INFO if zero.any() else PASS, zero.sum(),
        "Zero-value rows are often voids or placeholders; they are excluded from amount tests.")
    neg = std["amount"] < 0
    add("Negative amounts (credits / reversals)", INFO if neg.any() else PASS, neg.sum(),
        "Kept and reported by the credits test.")

    add("Exact duplicate rows in the file", WARN if raw_duplicate_rows else PASS, raw_duplicate_rows,
        "Rows identical in every original column. Could be a double posting or an extract issue.")

    if "status" in std:
        cancelled = is_cancelled(std["status"])
        add("Cancelled or void payments", INFO if cancelled.any() else PASS, cancelled.sum(),
            "Left out of the tests, so a cancelled check and its replacement do not look like a duplicate.")
    placeholder = std["payee_type"] == "Placeholder" if "payee_type" in std else pd.Series(False, index=std.index)
    add("Payments under a catch-all vendor name", WARN if placeholder.mean() > 0.05 else INFO if placeholder.any()
        else PASS, placeholder.sum(),
        "Names like 'Miscellaneous Vendor' stand for many different payees, so these rows are not tested. "
        "Ask for the real payee names.")

    names = std["vendor_raw"].dropna()
    collapsed = names.nunique() - names.str.upper().str.replace(r"[^A-Z0-9]", "", regex=True).nunique()
    add("Vendor names differing only by case, spacing or punctuation", INFO if collapsed else PASS,
        collapsed, "Merged automatically by vendor name cleaning.")

    if "payment_id" in std.columns:
        multi = std.dropna(subset=["payment_id"]).groupby("payment_id")["amount"].agg(["size", "nunique"])
        multi = multi[multi["size"] > 1]
        if len(multi):
            same = (multi["nunique"] == 1).mean()
            add("Amount repeated on every line of a payment", WARN if same > 0.5 else PASS,
                int((multi["nunique"] == 1).sum()),
                f"{same:.0%} of multi-line payment IDs repeat one amount on every line. If high, the "
                "mapped amount may be a header total and summing it would double count.")

    win = find_coverage_window(std)
    if win is not None and win.excluded_rows:
        add("Incomplete periods (low monthly volume)", WARN, win.excluded_rows,
            f"Months with under half the usual volume: {', '.join(win.low_months[:6])}"
            f"{' ...' if len(win.low_months) > 6 else ''}. Best-covered period is "
            f"{win.start:%Y-%m-%d} to {win.end:%Y-%m-%d}.")
    return checks


def dq_frame(checks: list[DQCheck]) -> pd.DataFrame:
    return pd.DataFrame([c.__dict__ for c in checks])
