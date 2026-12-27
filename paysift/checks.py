"""Audit analytics tests.

Each test returns rows in one common exception format:

    test | vendor | row_id | date | amount | group_key | detail

`row_id` is empty for vendor-level tests (Benford by vendor, name variants).
Most tests are plain SQL run with DuckDB on an in-memory table called `pay`,
so each rule can be read (and explained) as a query.

Every flag is an *exception for review*: something that deserves a second
look, not a conclusion that anything is wrong.
"""

from __future__ import annotations

from collections.abc import Callable

import duckdb
import pandas as pd
from scipy.stats import poisson
from pandas.tseries.holiday import USFederalHolidayCalendar

from paysift.benford import vendor_benford
from paysift.config import AnalysisConfig

EXCEPTION_COLUMNS = ["test", "vendor", "row_id", "date", "amount", "group_key", "detail"]

TEST_LABELS = {
    "duplicate_exact": "Exact duplicate (same vendor, amount and date)",
    "duplicate_invoice": "Duplicate invoice number",
    "duplicate_near": "Near duplicate (same vendor and amount within days)",
    "split_payment": "Possible split payment around approval limit",
    "just_below_threshold": "Just below approval limit",
    "vendor_outlier": "Unusually large for this vendor",
    "new_vendor_large": "New vendor with large first payment",
    "benford_vendor": "Vendor amounts do not follow Benford's Law",
    "name_variant": "Similar vendor name (possible duplicate vendor record)",
    "round_amount": "Large round-number amount",
    "weekend_holiday": "Paid on a weekend or public holiday",
    "negative_amount": "Credit with no matching payment",
}

TEST_SHORT = {
    "duplicate_exact": "Exact duplicate",
    "duplicate_invoice": "Duplicate invoice",
    "duplicate_near": "Near duplicate",
    "split_payment": "Split payment",
    "just_below_threshold": "Just below limit",
    "vendor_outlier": "Unusually large",
    "new_vendor_large": "New vendor, large 1st payment",
    "benford_vendor": "Benford (vendor)",
    "name_variant": "Similar vendor name",
    "round_amount": "Round amount",
    "weekend_holiday": "Weekend / holiday",
    "negative_amount": "Unmatched credit",
}

TEST_RATIONALE = {
    "duplicate_exact": "The same amount paid to the same vendor on the same day, on different payment "
                       "documents, is the most common way money is paid twice. The first payment in each "
                       "group is treated as the original and the rest are flagged.",
    "duplicate_invoice": "One invoice should be paid once. Invoice numbers are compared after removing "
                         "spaces, punctuation, leading zeros and an 'INV' prefix, so 'INV-0042' and "
                         "'42' match. Re-keyed invoices are a classic way duplicates slip past "
                         "system controls.",
    "duplicate_near": "The same amount to the same vendor a few days apart. Amounts the vendor is paid "
                      "regularly (4+ times in the file) are ignored as likely recurring charges "
                      "(rent, subscriptions).",
    "split_payment": "Two or more payments to one vendor within a short window, each under the approval "
                     "limit but together over it, similar in size, and unusual for that vendor's "
                     "normal pace (Poisson chance below 5%). Splitting purchases to avoid approval is a "
                     "well-known control bypass.",
    "just_below_threshold": "A vendor with repeated amounts within 5% under the approval limit. Amounts "
                            "chosen to stay under a limit tend to recur.",
    "vendor_outlier": "A payment far above what this vendor is normally paid, measured with a modified "
                      "z-score on log amounts (robust to the vendor's own outliers).",
    "new_vendor_large": "A vendor's first payment in the file is large (top 5% of all payments). New "
                        "vendors have no payment history to compare against.",
    "benford_vendor": "A vendor with 50+ payments spanning two orders of magnitude whose first digits "
                      "deviate from Benford's Law by more than Nigrini's 0.015 MAD cut-off and more than "
                      "chance allows for its sample size. Price lists can legitimately cause this.",
    "name_variant": "Two vendor names that are almost identical. Duplicate vendor master records can "
                    "hide duplicate payments or a look-alike vendor.",
    "round_amount": "Large exact multiples of 1,000. Real invoices rarely come out perfectly round; "
                    "estimates, advances and made-up amounts often do.",
    "weekend_holiday": "Payments dated on a weekend or US federal holiday fall outside normal "
                       "processing and are worth a check that they were properly approved.",
    "negative_amount": "Credits that do not reverse a payment of the same amount to the same vendor in the "
                       "previous 90 days. Matched reversals, and credit lines inside a payment that still "
                       "nets positive (retainage, deductions), are routine and are not flagged.",
}


def _empty() -> pd.DataFrame:
    return pd.DataFrame(columns=EXCEPTION_COLUMNS)


def _sql(con: duckdb.DuckDBPyConnection, query: str, test: str) -> pd.DataFrame:
    df = con.execute(query).df()
    if df.empty:
        return _empty()
    df.insert(0, "test", test)
    for c in EXCEPTION_COLUMNS:
        if c not in df.columns:
            df[c] = None
    return df[EXCEPTION_COLUMNS]


# ------------------------------------------------------------------ row tests


# 1. EXACT DUPLICATE. Same vendor, same amount, same day, but two payment documents.
# Why: it is the most common way money gets paid twice.
def duplicate_exact(con, cfg: AnalysisConfig, cols: set[str]) -> pd.DataFrame:
    """Same vendor, amount and date.

    If a payment ID is mapped, only rows on *different* payment documents
    count: identical lines inside one payment (several identical items on one
    check) are a data-shape question and are reported by the data quality
    step instead.
    """
    doc = "payment_id" in cols
    partition = "vendor, amount, date"
    first_doc = "FIRST(payment_id) OVER w AS first_doc," if doc else ""
    distinct = (f"COUNT(DISTINCT payment_id) OVER (PARTITION BY {partition}) AS docs"
                if doc else "2 AS docs")
    return _sql(con, f"""
        WITH dedup AS (       -- one row per payment document
            SELECT * FROM pay WHERE amount <> 0
            {"QUALIFY ROW_NUMBER() OVER (PARTITION BY " + partition + ", payment_id ORDER BY row_id) = 1"
             if doc else ""}
        ), g AS (
            SELECT *,
                   ROW_NUMBER() OVER w AS rn,
                   FIRST(row_id) OVER w AS first_row,
                   {first_doc}
                   COUNT(*) OVER w AS n
            FROM dedup
            WINDOW w AS (PARTITION BY {partition} ORDER BY row_id
                         ROWS BETWEEN UNBOUNDED PRECEDING AND UNBOUNDED FOLLOWING)
        ), d AS (SELECT *, {distinct} FROM g)
        SELECT vendor, row_id, date, amount,
               'DUP-' || first_row AS group_key,
               'Same vendor, amount and date as row ' || first_row
                 {"|| ' (payment ' || first_doc || ' vs ' || payment_id || ')'" if doc else ""}
                 || '; ' || n || ' payments in group' AS detail
        FROM d WHERE rn > 1 AND docs > 1
    """, "duplicate_exact")


# 2. DUPLICATE INVOICE. The same invoice number paid twice to one vendor.
# Numbers are cleaned first, so 'INV-0042' and '42' count as the same invoice.
# Why: retyping an invoice number slightly differently gets past most system checks.
def duplicate_invoice(con, cfg: AnalysisConfig, cols: set[str]) -> pd.DataFrame:
    if "invoice_number" not in cols:
        return _empty()
    return _sql(con, r"""
        WITH inv AS (
            SELECT *,
                   -- 'INV-00042' / 'inv 42' / '42' -> '42'; 'ABC-01234' / 'abc1234' -> 'ABC1234'
                   regexp_replace(
                       regexp_replace(regexp_replace(upper(invoice_number), '[^A-Z0-9]', '', 'g'), '^INV', ''),
                       '(^|[A-Z])0+([0-9])', '\1\2', 'g') AS inv_key
            FROM pay
            WHERE invoice_number IS NOT NULL AND amount > 0
        ), g AS (
            SELECT *,
                   ROW_NUMBER() OVER w AS rn,
                   FIRST(row_id) OVER w AS first_row,
                   FIRST(invoice_number) OVER w AS first_inv
            FROM inv
            WHERE inv_key <> ''
            WINDOW w AS (PARTITION BY vendor, inv_key ORDER BY date, row_id)
        )
        SELECT vendor, row_id, date, amount,
               'INV-' || first_row AS group_key,
               'Invoice "' || invoice_number || '" matches invoice "' || first_inv
                 || '" already paid in row ' || first_row AS detail
        FROM g WHERE rn > 1
    """, "duplicate_invoice")


# 3. NEAR DUPLICATE. Same vendor and amount, a few days apart (14 by default).
# Amounts paid 4+ times are skipped because they are probably rent or subscriptions.
# Why: an unpaid-looking invoice is often sent, and paid, a second time.
def duplicate_near(con, cfg: AnalysisConfig, cols: set[str]) -> pd.DataFrame:
    days = int(cfg.near_duplicate_days)
    return _sql(con, f"""
        WITH recurring AS (
            SELECT vendor, amount FROM pay GROUP BY vendor, amount HAVING COUNT(*) >= 4
        ), base AS (
            SELECT p.* FROM pay p
            ANTI JOIN recurring r ON p.vendor = r.vendor AND p.amount = r.amount
            WHERE p.amount >= {float(cfg.materiality)}
        ), pairs AS (
            SELECT b.vendor, b.row_id, b.date, b.amount, a.row_id AS earlier_row,
                   date_diff('day', a.date, b.date) AS gap,
                   ROW_NUMBER() OVER (PARTITION BY b.row_id ORDER BY a.date DESC) AS rn
            FROM base a JOIN base b
              ON a.vendor = b.vendor AND a.amount = b.amount
             AND b.date > a.date AND b.date <= a.date + INTERVAL {days} DAY
        )
        SELECT vendor, row_id, date, amount,
               'NEAR-' || earlier_row AS group_key,
               'Same amount paid to this vendor ' || gap || ' days earlier (row ' || earlier_row || ')' AS detail
        FROM pairs WHERE rn = 1
    """, "duplicate_near")


# 4. SPLIT PAYMENT. Payments that are each under the approval limit but add up past it.
# Why: splitting one purchase into parts is a known way to avoid needing approval.
def split_payment(con, cfg: AnalysisConfig, cols: set[str]) -> pd.DataFrame:
    """Payments to one vendor, each under the limit, that together exceed it.

    Three conditions, each with an audit reason:
    * short window (default 3 days): the parts of one purchase are paid together;
    * similar parts (largest / smallest <= 1.5): one invoice cut into pieces;
    * unusual for the vendor: a busy vendor paid in this range every day will
      always have such clusters, so the chance of seeing that many in-range
      payments in the window, given the vendor's own average rate (Poisson
      model), must be below `split_max_probability` (default 5%).
    """
    t = float(cfg.approval_threshold)
    lo = t * float(cfg.split_min_fraction)
    days = int(cfg.split_window_days)
    groups = con.execute(f"""
        WITH band AS (
            SELECT * FROM pay WHERE amount >= {lo} AND amount < {t}
        ), span AS (
            SELECT date_diff('day', MIN(date), MAX(date)) + 1 AS days FROM pay
        ), rate AS (          -- each vendor's average in-range payments per day
            SELECT vendor, COUNT(*) / ANY_VALUE(span.days) AS per_day
            FROM band, span GROUP BY vendor
        ), win AS (           -- every in-range payment opens a window of {days} days
            SELECT a.row_id AS anchor, a.vendor, b.row_id AS member, b.amount
            FROM band a JOIN band b
              ON a.vendor = b.vendor
             AND b.date BETWEEN a.date AND a.date + INTERVAL {days} DAY
        )
        SELECT w.anchor, w.vendor, COUNT(*) AS n, SUM(w.amount) AS total,
               MAX(w.amount) / MIN(w.amount) AS size_ratio,
               ANY_VALUE(r.per_day) * {days + 1} AS expected_in_window,
               LIST(w.member) AS members
        FROM win w JOIN rate r USING (vendor)
        GROUP BY w.anchor, w.vendor
        HAVING COUNT(*) >= 2 AND SUM(w.amount) >= {t}
    """).df()
    if groups.empty:
        return _empty()
    # P(at least n-1 other in-range payments in the window | vendor's normal rate)
    groups["p_chance"] = poisson.sf(groups["n"] - 2, groups["expected_in_window"])
    groups = groups[(groups["p_chance"] < cfg.split_max_probability)
                    & (groups["size_ratio"] <= cfg.split_max_ratio)]
    if groups.empty:
        return _empty()
    members = groups.explode("members").rename(columns={"members": "row_id"})
    members["row_id"] = members["row_id"].astype(int)
    members = members.sort_values(["row_id", "anchor"]).drop_duplicates("row_id")
    pay = con.execute("SELECT row_id, vendor, date, amount FROM pay").df().set_index("row_id")
    out = pay.loc[members["row_id"]].reset_index()
    out.insert(0, "test", "split_payment")
    out["group_key"] = ("SPLIT-" + members["anchor"].astype(str)).to_numpy()
    out["detail"] = [
        f"{n} payments within {days} days total {tot:,.2f}, each under the {t:,.0f} limit "
        f"(vendor normally has {mu:.2f} such payments per {days + 1} days; chance p = {p:.4f})"
        for n, tot, mu, p in zip(members["n"], members["total"], members["expected_in_window"],
                                 members["p_chance"])
    ]
    return out[EXCEPTION_COLUMNS]


# 5. JUST BELOW THE LIMIT. A vendor with 2+ payments within 5% under the approval limit.
# Why: amounts chosen to stay under a limit tend to repeat.
def just_below_threshold(con, cfg: AnalysisConfig, cols: set[str]) -> pd.DataFrame:
    """Repeated amounts just under the limit (one on its own is weak evidence)."""
    t = float(cfg.approval_threshold)
    lo = t * (1 - float(cfg.just_below_band))
    return _sql(con, f"""
        WITH jb AS (
            SELECT *, COUNT(*) OVER (PARTITION BY vendor) AS n_vendor
            FROM pay WHERE amount >= {lo} AND amount < {t}
        )
        SELECT vendor, row_id, date, amount, NULL AS group_key,
               printf('%.1f', 100 * ({t} - amount) / {t}) || '% below the ' || printf('%,.0f', {t})
                 || ' limit; vendor has ' || n_vendor || ' payments in this band' AS detail
        FROM jb WHERE n_vendor >= {int(cfg.just_below_min_count)}
    """, "just_below_threshold")


# 6. ROUND AMOUNT. Large exact multiples of 1,000.
# Why: real invoices rarely come out perfectly round; estimates and made-up amounts often do.
def round_amount(con, cfg: AnalysisConfig, cols: set[str]) -> pd.DataFrame:
    unit, mn = float(cfg.round_amount_unit), float(cfg.round_amount_min)
    return _sql(con, f"""
        SELECT vendor, row_id, date, amount, NULL AS group_key,
               'Exact multiple of ' || printf('%,.0f', {unit}) AS detail
        FROM pay WHERE amount >= {mn} AND amount % {unit} = 0
    """, "round_amount")


# 7. UNUSUALLY LARGE. A payment far above what this vendor is normally paid.
# It compares with the vendor's median, which one huge payment cannot distort.
# Why: it can be a typing mistake (an extra zero) or a payment to the wrong vendor.
def vendor_outlier(con, cfg: AnalysisConfig, cols: set[str]) -> pd.DataFrame:
    # Modified z-score (Iglewicz & Hoaglin 1993) on log10(amount):
    #   z = 0.6745 * (x - median) / MAD
    # If MAD is 0 (most payments identical) fall back to 1.2533 * mean absolute
    # deviation, the usual substitute.
    return _sql(con, f"""
        WITH pos AS (
            SELECT *, log10(amount) AS lx FROM pay WHERE amount > 0
        ), med AS (
            SELECT vendor, median(lx) AS m, COUNT(*) AS n, median(amount) AS typical
            FROM pos GROUP BY vendor HAVING COUNT(*) >= {int(cfg.outlier_min_history)}
        ), spread AS (
            SELECT p.vendor, median(abs(p.lx - m.m)) AS mad, avg(abs(p.lx - m.m)) AS meanad
            FROM pos p JOIN med m USING (vendor) GROUP BY p.vendor
        ), scored AS (
            SELECT p.*, m.typical, m.n,
                   CASE WHEN s.mad > 0 THEN 0.6745 * (p.lx - m.m) / s.mad
                        WHEN s.meanad > 0 THEN (p.lx - m.m) / (1.2533 * s.meanad)
                   END AS z
            FROM pos p JOIN med m USING (vendor) JOIN spread s USING (vendor)
        )
        SELECT vendor, row_id, date, amount, NULL AS group_key,
               'Modified z = ' || printf('%.1f', z) || '; vendor median payment '
                 || printf('%,.2f', typical) || ' over ' || n || ' payments' AS detail
        FROM scored WHERE z > {float(cfg.outlier_z)} AND amount >= {float(cfg.materiality)}
    """, "vendor_outlier")


# 8. NEW VENDOR, LARGE FIRST PAYMENT. The first payment is in the top 5% of all payments.
# Why: there is no history to compare it with, and fake vendors look like this.
def new_vendor_large(con, cfg: AnalysisConfig, cols: set[str]) -> pd.DataFrame:
    return _sql(con, f"""
        WITH bounds AS (
            SELECT MIN(date) AS start, quantile_cont(amount, {float(cfg.new_vendor_percentile)}) AS big
            FROM pay WHERE amount > 0
        ), firsts AS (
            SELECT *, ROW_NUMBER() OVER (PARTITION BY vendor ORDER BY date, row_id) AS rn
            FROM pay WHERE amount > 0
        )
        SELECT f.vendor, f.row_id, f.date, f.amount, NULL AS group_key,
               'First payment to this vendor in the file is in the top '
                 || {round((1 - cfg.new_vendor_percentile) * 100)} || '% of all payments (>= '
                 || printf('%,.2f', b.big) || ')' AS detail
        FROM firsts f, bounds b
        WHERE f.rn = 1 AND f.amount >= b.big
          AND f.date > b.start + INTERVAL {int(cfg.new_vendor_grace_days)} DAY
    """, "new_vendor_large")


# 9. WEEKEND OR HOLIDAY. Payments dated when the office is normally closed.
# Why: they may have skipped the normal approval process.
def weekend_holiday(con, cfg: AnalysisConfig, cols: set[str]) -> pd.DataFrame:
    return _sql(con, """
        SELECT vendor, row_id, date, amount, NULL AS group_key,
               CASE WHEN is_holiday THEN 'Paid on a US federal holiday'
                    ELSE 'Paid on a ' || dayname(date) END AS detail
        FROM pay WHERE dayofweek(date) IN (0, 6) OR is_holiday
    """, "weekend_holiday")


# 10. UNMATCHED CREDIT. Money back from a vendor with no matching payment in the last 90 days.
# Why: it may be a refund recorded against the wrong vendor, or recorded twice.
def negative_amount(con, cfg: AnalysisConfig, cols: set[str]) -> pd.DataFrame:
    """Credits with no matching original payment.

    Not flagged, because they are routine:
    * a credit that exactly reverses an earlier payment to the same vendor
      within 90 days;
    * a credit line inside a payment document that still nets positive
      (retainage, deductions or offsets taken from a larger payment).
    What is left (an unmatched refund, a credit memo taken twice, a reversal of
    a payment that was never made) deserves a look.
    """
    doc = "payment_id" in cols
    return _sql(con, f"""
        WITH neg AS (SELECT * FROM pay WHERE amount < 0)
        {", doc AS (SELECT payment_id, SUM(amount) AS net FROM pay GROUP BY payment_id)" if doc else ""}
        SELECT n.vendor, n.row_id, n.date, n.amount, NULL AS group_key,
               'Credit with no payment of ' || printf('%,.2f', -n.amount)
                 || ' to this vendor in the prior 90 days' AS detail
        FROM neg n
        {"LEFT JOIN doc d ON d.payment_id = n.payment_id" if doc else ""}
        WHERE NOT EXISTS (
            SELECT 1 FROM pay p
            WHERE p.vendor = n.vendor AND p.amount = -n.amount
              AND p.date BETWEEN n.date - INTERVAL 90 DAY AND n.date
        )
        {"AND (n.payment_id IS NULL OR d.net <= 0)" if doc else ""}
    """, "negative_amount")


ROW_TESTS: dict[str, Callable] = {
    "duplicate_exact": duplicate_exact,
    "duplicate_invoice": duplicate_invoice,
    "duplicate_near": duplicate_near,
    "split_payment": split_payment,
    "just_below_threshold": just_below_threshold,
    "vendor_outlier": vendor_outlier,
    "new_vendor_large": new_vendor_large,
    "round_amount": round_amount,
    "weekend_holiday": weekend_holiday,
    "negative_amount": negative_amount,
}


# ------------------------------------------------------------------ vendor tests


# 11. BENFORD'S LAW. In natural amounts, about 30% start with 1 and only 5% with 9.
# This flags vendors whose amounts are far from that pattern.
# Why: invented amounts rarely follow it (but fixed price lists don't either).
def benford_vendor_exceptions(pay: pd.DataFrame, cfg: AnalysisConfig) -> tuple[pd.DataFrame, pd.DataFrame]:
    vb = vendor_benford(pay, cfg.benford_min_count)
    bad = vb[vb["conformity"] == "Nonconformity"]
    totals = pay.groupby("vendor")["amount"].sum()
    exc = pd.DataFrame({
        "test": "benford_vendor", "vendor": bad["vendor"], "row_id": None, "date": pd.NaT,
        "amount": bad["vendor"].map(totals).values, "group_key": None,
        "detail": [f"First-digit MAD {m:.4f} over {n} payments (Nigrini nonconformity > 0.015; "
                   f"chance alone stays under {c:.4f} 99% of the time)"
                   for m, n, c in zip(bad["mad"], bad["n"], bad["chance_limit"])],
    })
    return (exc if len(exc) else _empty()), vb


# 12. SIMILAR VENDOR NAME. Two vendor names that are almost identical.
# Why: one vendor recorded twice can hide duplicate payments, or a look-alike fake vendor.
def name_variant_exceptions(variants: pd.DataFrame) -> pd.DataFrame:
    if variants.empty:
        return _empty()
    others = variants.groupby("cluster_id")["vendor"].apply(list)
    detail = [
        "Similar to: " + "; ".join(v for v in others[c] if v != name)[:300]
        for c, name in zip(variants["cluster_id"], variants["vendor"])
    ]
    return pd.DataFrame({
        "test": "name_variant", "vendor": variants["vendor"], "row_id": None, "date": pd.NaT,
        "amount": variants["total"], "group_key": "NAME-" + variants["cluster_id"].astype(str),
        "detail": detail,
    })


# ------------------------------------------------------------------ runner


def prepare_pay(analysed: pd.DataFrame) -> pd.DataFrame:
    pay = analysed.copy()
    years = pay["date"].dt.year
    if len(pay):
        hol = USFederalHolidayCalendar().holidays(f"{years.min()}-01-01", f"{years.max()}-12-31")
        pay["is_holiday"] = pay["date"].isin(hol)
    else:
        pay["is_holiday"] = False
    return pay


def run_row_tests(pay: pd.DataFrame, cfg: AnalysisConfig) -> pd.DataFrame:
    con = duckdb.connect()
    con.register("pay", pay)
    cols = set(pay.columns)
    frames = [fn(con, cfg, cols) for fn in ROW_TESTS.values()]
    con.close()
    frames = [f for f in frames if not f.empty]
    if not frames:
        return _empty()
    out = pd.concat(frames, ignore_index=True)
    out["row_id"] = out["row_id"].astype("Int64")
    out["amount"] = out["amount"].astype(float)
    return out


def ensure_types(exc: pd.DataFrame) -> pd.DataFrame:
    exc = exc.copy()
    exc["row_id"] = pd.array(exc["row_id"], dtype="Int64")
    exc["amount"] = exc["amount"].astype(float)
    exc["date"] = pd.to_datetime(exc["date"])
    for c in ("test", "vendor", "group_key", "detail"):
        exc[c] = exc[c].astype("string")
    return exc


def label(test: str) -> str:
    return TEST_LABELS.get(test, test)

