"""Benford's Law tests (first digit and first two digits).

In many naturally occurring financial datasets the leading digit d appears
with probability log10(1 + 1/d): about 30% of amounts start with 1 and under
5% start with 9. Invented or manipulated amounts often do not follow this.

Conformity is judged with the Mean Absolute Deviation (MAD) and the cut-offs
from Mark Nigrini's "Benford's Law" (2012). MAD is used instead of a
chi-square test because chi-square rejects almost everything on large files.

A deviation is a reason to look, not evidence of wrongdoing: fixed fees, price
lists and caps all create legitimate digit spikes.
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


def chance_mad_limit(n: int, q: float = 0.99, sims: int = 4000, seed: int = 7) -> float:
    """MAD that pure chance stays under with probability q for a sample of n.

    Nigrini's cut-offs are meant for large files. A vendor with 60 payments
    deviates from Benford by chance alone, so each vendor is also compared with
    simulated samples of the same size drawn from a perfect Benford
    distribution (Monte Carlo).
    """
    rng = np.random.default_rng(seed + n)
    p = expected(1).to_numpy()
    sample = rng.multinomial(n, p, size=sims) / n
    return float(np.quantile(np.abs(sample - p).mean(axis=1), q))


def vendor_benford(std: pd.DataFrame, min_count: int = 50, min_span: float = 100) -> pd.DataFrame:
    """First-digit Benford test per vendor (vectorised).

    A vendor is only tested when Benford can reasonably apply:
    * at least `min_count` payments of 10 or more, and
    * amounts span about two orders of magnitude (95th / 5th percentile >= 100).
      Amounts in a narrow band (a fixed monthly fee) can never follow Benford,
      and testing them only creates noise.

    A vendor is 'Nonconformity' when its MAD is above Nigrini's 0.015 cut-off
    AND above what chance would produce 99% of the time for its sample size.
    """
    cols = ["vendor", "n", "span", "mad", "chance_limit", "conformity"]
    x = std.loc[std["amount"].abs() >= 10, ["vendor", "amount"]].copy()
    x["amount"] = x["amount"].abs()
    counts = x.groupby("vendor").size()
    x = x[x["vendor"].isin(counts.index[counts >= min_count])]
    if x.empty:
        return pd.DataFrame(columns=cols)
    a = x["amount"].to_numpy(dtype=float)
    x["d"] = np.floor(a / 10 ** np.floor(np.log10(a) + 1e-9) + 1e-9).astype(int)
    q = x.groupby("vendor")["amount"].quantile([0.05, 0.95]).unstack()
    digits = pd.crosstab(x["vendor"], x["d"]).reindex(columns=range(1, 10), fill_value=0)
    n = digits.sum(axis=1)
    mad = (digits.div(n, axis=0) - expected(1).to_numpy()).abs().mean(axis=1)
    out = pd.DataFrame({"vendor": digits.index, "n": n.to_numpy(),
                        "span": (q[0.95] / q[0.05]).reindex(digits.index).round(1).to_numpy(),
                        "mad": mad.round(4).to_numpy()})
    limits: dict[int, float] = {}
    for b in {int(round(v, -1)) or int(v) for v in out["n"]}:
        limits[b] = chance_mad_limit(b)
    out["chance_limit"] = [round(limits[int(round(v, -1)) or int(v)], 4) for v in out["n"]]
    out["conformity"] = [conformity(m, 1) for m in out["mad"]]
    out.loc[(out["conformity"] == "Nonconformity") & (out["mad"] <= out["chance_limit"]),
            "conformity"] = "Within chance for sample size"
    narrow = out["span"] < min_span
    out.loc[narrow, "conformity"] = "Not applicable (narrow range)"
    out.loc[narrow, "chance_limit"] = np.nan
    return out[cols].reset_index(drop=True)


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
