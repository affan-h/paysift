"""Benford's Law on the whole file (first two digits).

In many naturally occurring financial datasets the leading digit d appears
with probability log10(1 + 1/d): about 30% of amounts start with 1 and under
5% start with 9. Invented or manipulated amounts often do not follow this.

Conformity is judged with the Mean Absolute Deviation (MAD) and the cut-offs
from Mark Nigrini's "Benford's Law" (2012). MAD is used instead of a
chi-square test because chi-square rejects almost everything on large files.

This describes the file. It is not used to flag or score vendors: a per-vendor version
failed 40% of the Chicago vendors it could judge, so it could not separate anything.
Fixed fees, price lists and caps all create legitimate digit spikes.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

# Nigrini (2012) MAD cut-offs: (upper bound, label)
MAD_LIMITS = {
    1: [(0.006, "Close conformity"), (0.012, "Acceptable conformity"),
        (0.015, "Marginally acceptable"), (np.inf, "Nonconformity")],
    2: [(0.0012, "Close conformity"), (0.0018, "Acceptable conformity"),
        (0.0022, "Marginally acceptable"), (np.inf, "Nonconformity")],
}


def expected(digits: int) -> pd.Series:
    lo, hi = (1, 9) if digits == 1 else (10, 99)
    d = np.arange(lo, hi + 1)
    return pd.Series(np.log10(1 + 1 / d), index=d)


def leading_digits(amounts: pd.Series, digits: int) -> pd.Series:
    """First one or two digits of each amount >= 10 (smaller amounts are dropped)."""
    x = amounts.abs()
    x = x[x >= 10].to_numpy(dtype=float)
    power = np.floor(np.log10(x) + 1e-9) - (digits - 1)
    return pd.Series(np.floor(x / 10**power + 1e-9).astype(int))


def conformity(mad: float, digits: int) -> str:
    for limit, label in MAD_LIMITS[digits]:
        if mad <= limit:
            return label
    return "Nonconformity"


def benford_table(amounts: pd.Series, digits: int = 2) -> tuple[pd.DataFrame, float, int]:
    """Observed vs expected proportions with a z-statistic per digit.

    Returns (table, MAD, n).
    """
    ld = leading_digits(amounts, digits)
    n = len(ld)
    exp = expected(digits)
    if n == 0:
        return pd.DataFrame(), float("nan"), 0
    obs_count = ld.value_counts().reindex(exp.index, fill_value=0)
    obs = obs_count / n
    diff = (obs - exp).abs()
    cc = np.minimum(1 / (2 * n), diff)  # continuity correction (Nigrini)
    z = (diff - cc) / np.sqrt(exp * (1 - exp) / n)
    table = pd.DataFrame({
        "digits": exp.index, "count": obs_count.values, "observed": obs.values,
        "expected": exp.values, "z": z.values.round(2),
    })
    table["excess_count"] = (table["count"] - table["expected"] * n).round(0).astype(int)
    mad = float(diff.mean())
    return table, mad, n


def top_digit_spikes(std: pd.DataFrame, table: pd.DataFrame, top: int = 5) -> pd.DataFrame:
    """The most over-represented first-two-digit combinations and the amounts behind them.

    This turns 'the file does not follow Benford' into 'here is what to look at'.
    """
    spikes = table[(table["z"] > 1.96) & (table["excess_count"] > 0)].nlargest(top, "excess_count")
    amounts = std.loc[std["amount"].abs() >= 10, "amount"]
    ld = leading_digits(amounts, 2)
    ld.index = amounts.index
    rows = []
    for _, r in spikes.iterrows():
        sel = amounts[ld == r["digits"]]
        common = sel.value_counts().head(3)
        rows.append({
            "digits": int(r["digits"]), "count": int(r["count"]), "excess_count": int(r["excess_count"]),
            "z": r["z"],
            "most_common_amounts": ", ".join(f"{a:,.2f} (x{c})" for a, c in common.items()),
        })
    return pd.DataFrame(rows)
