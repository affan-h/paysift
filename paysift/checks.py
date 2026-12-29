"""The 12 audit tests.

Eleven are SQL queries run with DuckDB on three in-memory tables:

    pay      one row per payment
    lines    one row per line of the file (only the invoice test needs it)
    alike    vendor records with almost identical names, in numbered groups

The twelfth (similar vendor names) uses fuzzy matching in vendors.py.

Every test returns the same columns: test | vendor | row_id | date | amount | group_key | detail.
A flag is an *exception for review*: a reason to look, not a conclusion.
"""

from __future__ import annotations

from collections.abc import Callable

import duckdb
import pandas as pd
from pandas.tseries.holiday import USFederalHolidayCalendar
from scipy.stats import poisson

from paysift.config import AnalysisConfig

EXCEPTION_COLUMNS = ["test", "vendor", "row_id", "date", "amount", "group_key", "detail"]

TEST_LABELS = {
    "duplicate_exact": "Exact duplicate (same vendor, amount and date)",
    "duplicate_invoice": "Duplicate invoice number",
    "duplicate_near": "Near duplicate (same vendor and amount within days)",
    "duplicate_lookalike": "Same amount paid to a look-alike vendor record",
    "split_payment": "Possible split payment around approval limit",
    "vendor_outlier": "Unusually large for this vendor",
    "just_below_threshold": "Just below approval limit",
    "new_vendor_large": "New vendor with large first payment",
    "round_amount": "Large round-number amount",
    "weekend_holiday": "Paid on a weekend or public holiday",
    "negative_amount": "Credit with no matching payment",
    "name_variant": "Similar vendor name (possible duplicate vendor record)",
}

TEST_SHORT = {
    "duplicate_exact": "Exact duplicate",
    "duplicate_invoice": "Duplicate invoice",
    "duplicate_near": "Near duplicate",
    "duplicate_lookalike": "Look-alike vendor paid",
    "split_payment": "Split payment",
    "vendor_outlier": "Unusually large",
    "just_below_threshold": "Just below limit",
    "new_vendor_large": "New vendor, large 1st payment",
    "round_amount": "Round amount",
    "weekend_holiday": "Weekend / holiday",
    "negative_amount": "Unmatched credit",
    "name_variant": "Similar vendor name",
}

TEST_RATIONALE = {
    "duplicate_exact": "The most common way money is paid twice. The first payment in each group is treated as the "
                       "original. Standing prices (an amount paid on several different days) are ignored.",
    "duplicate_invoice": "One invoice should be paid once. Numbers are cleaned first, so 'INV-0042' and '42' match. "
                         "Equal instalments on one invoice are a normal reason for this flag.",
    "duplicate_near": "An invoice that looks unpaid is often sent, and paid, again a few days later. "
                      "Standing prices are ignored.",
    "duplicate_lookalike": "If a vendor is on file twice under slightly different names, the same bill can be paid "
                           "once to each record, and a check on one vendor at a time will miss it.",
    "split_payment": "Splitting one purchase into parts under the approval limit avoids sign-off. Payments under a "
                     "contract are ignored, because the contract itself was approved.",
    "vendor_outlier": "A payment far above what this vendor is normally paid can be a typing error or a payment to "
                      "the wrong vendor.",
    "just_below_threshold": "Amounts chosen to stay under a limit tend to repeat. Payments under a contract are "
                            "ignored.",
    "new_vendor_large": "There is no history to compare the payment with. New means not seen earlier in the file.",
    "round_amount": "Real invoices are rarely perfectly round, but retainers, grants and settlements often are.",
    "weekend_holiday": "The payment may have skipped normal processing. Days when the organisation clearly ran a "
                       "normal payment run are ignored.",
    "negative_amount": "A refund with no matching payment may be recorded against the wrong vendor, or twice.",
    "name_variant": "One vendor recorded twice can hide duplicate payments.",
}


def _empty() -> pd.DataFrame:
    return pd.DataFrame(columns=EXCEPTION_COLUMNS)


def _sql(con: duckdb.DuckDBPyConnection, query: str, test: str) -> pd.DataFrame:
    df = con.execute(query).df()
    if df.empty:
        return _empty()
    df.insert(0, "test", test)
    if "group_key" not in df:
        df["group_key"] = None
    return df[EXCEPTION_COLUMNS]


# Used by both duplicate tests: amounts this vendor is paid on many different days (rent, a day rate).
STANDING_PRICES = """standing AS (
            SELECT vendor, amount FROM {table} GROUP BY vendor, amount HAVING COUNT(DISTINCT date) >= {days}
        )"""


# ------------------------------------------------------------------ main tests


# 1. EXACT DUPLICATE. Same vendor, same amount, same day, but two different payments.
# Why: it is the most common way money gets paid twice.
def duplicate_exact(con, cfg: AnalysisConfig) -> pd.DataFrame:
    return _sql(con, f"""
        WITH {STANDING_PRICES.format(days=cfg.standing_price_days, table="pay")},
        numbered AS (
            SELECT p.*,
                   ROW_NUMBER() OVER (PARTITION BY vendor, amount, date ORDER BY row_id) AS nth,
                   MIN(row_id)  OVER (PARTITION BY vendor, amount, date) AS first_row
            FROM pay p ANTI JOIN standing s USING (vendor, amount)
            WHERE amount > 0
        )
        SELECT vendor, row_id, date, amount, 'DUP-' || first_row AS group_key,
               'Same vendor, amount and date as the payment in row ' || first_row AS detail
        FROM numbered WHERE nth > 1
    """, "duplicate_exact")


# 2. DUPLICATE INVOICE. The same invoice number on two payments to one vendor, for nearly the same amount.
# Numbers are cleaned first, so 'INV-0042' and '42' count as the same invoice. Letters added to a number
# are ignored if the plain number was paid too: '437611-REP' = '437611', but '2025JAN' is not '2025FEB'.
# Very different amounts are ignored: they are usually part-payments, or an account number used as an invoice number.
# Why: retyping an invoice number slightly differently gets past most system checks.
def duplicate_invoice(con, cfg: AnalysisConfig) -> pd.DataFrame:
    if "invoice_number" not in con.execute("SELECT * FROM lines LIMIT 0").df():
        return _empty()
    return _sql(con, rf"""
        WITH cleaned AS (
            SELECT vendor, payment_row, date, invoice_number, amount,
                   regexp_replace(                                         -- 'ABC01234' -> 'ABC1234'
                       regexp_replace(                                     -- 'INV42'    -> '42'
                           regexp_replace(upper(invoice_number), '[^A-Z0-9]', '', 'g'),
                       '^INV', ''), '(^|[A-Z])0+([0-9])', '\1\2', 'g') AS number
            FROM lines WHERE invoice_number IS NOT NULL
        ), paid AS (                                                       -- one row per invoice per payment
            SELECT vendor, number, regexp_replace(number, '([0-9]{{4,}})[A-Z]{{2,}}$', '\1') AS plain,
                   payment_row AS row_id, MIN(date) AS date, SUM(amount) AS amount, MIN(invoice_number) AS invoice_number
            FROM cleaned WHERE number <> '' GROUP BY vendor, number, payment_row HAVING SUM(amount) > 0
        )
        SELECT b.vendor, b.row_id, b.date, b.amount, 'INV-' || MIN(a.row_id) AS group_key,
               'Invoice "' || b.invoice_number || '" matches invoice "' || arg_min(a.invoice_number, a.row_id)
                 || '", already paid in row ' || MIN(a.row_id) AS detail
        FROM paid a JOIN paid b
          ON a.vendor = b.vendor AND a.plain = b.plain AND a.row_id <> b.row_id
         AND (a.number = b.number OR a.number = a.plain OR b.number = b.plain)
         AND (a.date < b.date OR (a.date = b.date AND a.row_id < b.row_id))
         AND abs(a.amount - b.amount) <= {cfg.invoice_amount_tolerance} * b.amount
        GROUP BY b.vendor, b.number, b.row_id, b.date, b.amount, b.invoice_number
    """, "duplicate_invoice")


# 3. NEAR DUPLICATE. Same vendor and amount, up to 30 days apart.
# If the file has invoice numbers, each invoice is compared too, not only whole checks. So an invoice paid
# again inside a bigger check, or under a different number, is still found.
# Why: an invoice that looks unpaid is often sent, and paid, a second time.
def duplicate_near(con, cfg: AnalysisConfig) -> pd.DataFrame:
    invoices = ""
    if "invoice_number" in con.execute("SELECT * FROM lines LIMIT 0").df():
        invoices = """UNION
            SELECT l.vendor, l.payment_row, p.date, round(SUM(l.amount), 2), p.amount
            FROM lines l JOIN pay p ON p.row_id = l.payment_row WHERE l.invoice_number IS NOT NULL
            GROUP BY l.vendor, l.payment_row, l.invoice_number, p.date, p.amount"""
    return _sql(con, f"""
        WITH bills AS (                    -- whole payments, plus the invoices inside them
            SELECT vendor, row_id, date, amount, amount AS payment_total FROM pay {invoices}
        ), {STANDING_PRICES.format(days=cfg.standing_price_days, table="bills")},
        candidates AS (
            SELECT b.* FROM bills b ANTI JOIN standing s USING (vendor, amount) WHERE amount >= {cfg.near_duplicate_min}
        )
        SELECT b.vendor, b.row_id, b.date, b.amount, 'NEAR-' || MIN(a.row_id) AS group_key,
               'Same amount paid to this vendor ' || date_diff('day', MAX(a.date), b.date)
                 || ' days earlier, in row ' || last(a.row_id ORDER BY a.date, a.row_id) AS detail
        FROM candidates a JOIN candidates b
          ON a.vendor = b.vendor AND a.amount = b.amount AND a.row_id <> b.row_id
         AND b.date BETWEEN a.date AND a.date + INTERVAL {cfg.near_duplicate_days} DAY
         AND (b.date > a.date              -- on the same day, two equal payments are already an exact duplicate
              OR (b.row_id > a.row_id AND b.payment_total <> a.payment_total))
        GROUP BY b.vendor, b.row_id, b.date, b.amount
    """, "duplicate_near")


# 4. LOOK-ALIKE VENDOR PAID. The same amount paid to two vendor records with almost identical names.
# Why: if "Acme Supply" and "Acme Suply" are both on file, one bill can be paid to each of them,
# and tests that look at one vendor at a time cannot see it.
def duplicate_lookalike(con, cfg: AnalysisConfig) -> pd.DataFrame:
    return _sql(con, f"""
        WITH {STANDING_PRICES.format(days=cfg.standing_price_days, table="pay")},
        candidates AS (
            SELECT p.*, cluster_id FROM pay p JOIN alike USING (vendor)
            ANTI JOIN standing s USING (vendor, amount) WHERE amount >= {cfg.materiality}
        )
        SELECT b.vendor, b.row_id, b.date, b.amount, 'ALIKE-' || MIN(a.row_id) AS group_key,
               'Same amount paid to ' || MIN(a.vendor) || ' within {cfg.near_duplicate_days} days' AS detail
        FROM candidates a JOIN candidates b
          ON a.cluster_id = b.cluster_id AND a.vendor <> b.vendor AND a.amount = b.amount
         AND b.date BETWEEN a.date AND a.date + INTERVAL {cfg.near_duplicate_days} DAY
         AND (b.date > a.date OR b.row_id > a.row_id)
        GROUP BY b.vendor, b.row_id, b.date, b.amount
    """, "duplicate_lookalike")


# 5. SPLIT PAYMENT. Payments that are each under the approval limit but add up past it within 5 days.
# Busy vendors do this all the time by accident, so the group must also be unusual for the vendor.
# "Unusual" uses the pace of the vendor's other payments: if it is normally paid twice a week, two payments in
# five days mean nothing. The Poisson formula gives the chance of that many payments at that pace,
# and only groups with a chance under 0.5% are flagged.
# Payments under a contract are left out: the contract was approved, so there is no limit to avoid.
# Why: splitting one purchase into parts is a known way to avoid needing approval.
def split_payment(con, cfg: AnalysisConfig) -> pd.DataFrame:
    limit, days = cfg.approval_threshold, cfg.split_window_days
    groups = con.execute(f"""
        WITH band AS (            -- payments big enough to be a part, but under the limit
            SELECT * FROM pay
            WHERE payee_type = 'Vendor' AND contract IS NULL
              AND amount >= {limit * cfg.split_min_fraction} AND amount < {limit}
        ), totals AS (            -- how many such payments each vendor has in the whole file
            SELECT vendor, COUNT(*) AS n_vendor FROM band GROUP BY vendor
        ), span AS (
            SELECT date_diff('day', MIN(date), MAX(date)) + 1 AS n_days FROM pay
        )
        SELECT a.row_id AS anchor, COUNT(*) AS n, SUM(b.amount) AS total,
               -- pace from the vendor's OTHER payments, so a split cannot make itself look normal
               (ANY_VALUE(n_vendor) - COUNT(*)) / ANY_VALUE(n_days) * {days + 1} AS expected, LIST(b.row_id) AS members
        FROM band a
        JOIN band b ON a.vendor = b.vendor AND b.date BETWEEN a.date AND a.date + INTERVAL {days} DAY
        JOIN totals ON totals.vendor = a.vendor CROSS JOIN span
        GROUP BY a.row_id
        HAVING COUNT(*) >= 2 AND SUM(b.amount) >= {limit}
    """).df()
    # chance of at least n - 1 other payments in the window, at the vendor's normal pace
    groups["chance"] = poisson.sf(groups["n"] - 2, groups["expected"])
    groups = groups[groups["chance"] < cfg.split_max_probability]
    if groups.empty:
        return _empty()
    parts = groups.explode("members").rename(columns={"members": "row_id"})
    parts["row_id"] = parts["row_id"].astype("int64")
    parts = parts.sort_values(["row_id", "anchor"]).drop_duplicates("row_id")
    out = parts.merge(con.execute("SELECT row_id, vendor, date, amount FROM pay").df(), on="row_id")
    out["test"] = "split_payment"
    out["group_key"] = "SPLIT-" + out["anchor"].astype(str)
    out["detail"] = [f"{n} payments within {days} days total {total:,.2f}, each under the {limit:,.0f} limit"
                     for n, total in zip(out["n"], out["total"])]
    return out[EXCEPTION_COLUMNS]


# 6. UNUSUALLY LARGE. A payment far above what this vendor is normally paid.
# Modified z-score (Iglewicz & Hoaglin) on log10(amount): 0.6745 * (x - median) / MAD, flagged above 3.5.
# The median and MAD (median distance from the median) are barely moved by one huge payment, unlike the
# mean. If MAD is 0 (most payments identical), 1.2533 * the average distance is the usual substitute.
# Why: it can be a typing mistake (an extra zero) or a payment to the wrong vendor.
def vendor_outlier(con, cfg: AnalysisConfig) -> pd.DataFrame:
    return _sql(con, f"""
        WITH pos AS (
            SELECT *, log10(amount) AS x FROM pay WHERE amount > 0 AND payee_type = 'Vendor'
        ), med AS (
            SELECT vendor, median(x) AS m, COUNT(*) AS n, median(amount) AS typical
            FROM pos GROUP BY vendor HAVING COUNT(*) >= {cfg.outlier_min_history}
        ), spread AS (
            SELECT vendor, median(abs(x - m)) AS mad, avg(abs(x - m)) AS mean_dist
            FROM pos JOIN med USING (vendor) GROUP BY vendor
        ), scored AS (
            SELECT pos.*, typical, n,
                   CASE WHEN mad > 0 THEN 0.6745 * (x - m) / mad
                        WHEN mean_dist > 0 THEN (x - m) / (1.2533 * mean_dist) END AS z
            FROM pos JOIN med USING (vendor) JOIN spread USING (vendor)
        )
        SELECT vendor, row_id, date, amount,
               printf('%.0f', amount / typical) || ' times this vendor''s typical payment of '
                 || printf('%,.2f', typical) || ' (z = ' || printf('%.1f', z) || ')' AS detail
        FROM scored WHERE z > {cfg.outlier_z} AND amount >= {cfg.materiality}
    """, "vendor_outlier")


# ------------------------------------------------------------------ supporting tests


# 7. JUST BELOW THE LIMIT. A vendor with 2+ payments within 5% under the approval limit.
# Payments under a contract are left out, as in test 5.
# Why: amounts chosen to stay under a limit tend to repeat.
def just_below_threshold(con, cfg: AnalysisConfig) -> pd.DataFrame:
    limit = cfg.approval_threshold
    return _sql(con, f"""
        SELECT vendor, row_id, date, amount,
               printf('%.1f', 100 * (1 - amount / {limit})) || '% below the limit; '
                 || COUNT(*) OVER (PARTITION BY vendor) || ' such payments to this vendor' AS detail
        FROM pay
        WHERE payee_type = 'Vendor' AND contract IS NULL
          AND amount >= {limit * (1 - cfg.just_below_band)} AND amount < {limit}
        QUALIFY COUNT(*) OVER (PARTITION BY vendor) >= {cfg.just_below_min_count}
    """, "just_below_threshold")


# 8. NEW VENDOR, LARGE FIRST PAYMENT. The first payment is in the top 5% of all payments.
# first_seen looks at the whole file, including months left out of the analysis.
# Why: there is no history to compare it with, and fake vendors look like this.
def new_vendor_large(con, cfg: AnalysisConfig) -> pd.DataFrame:
    return _sql(con, f"""
        WITH bounds AS (
            SELECT MIN(date) AS start, quantile_cont(amount, {cfg.new_vendor_percentile}) AS big
            FROM pay WHERE amount > 0
        )
        SELECT vendor, row_id, date, amount,
               'First payment to this vendor in the file, and among the largest '
                 || {round((1 - cfg.new_vendor_percentile) * 100)} || '% of all payments' AS detail
        FROM pay, bounds
        WHERE payee_type = 'Vendor' AND amount >= big AND date = first_seen
          AND date > start + INTERVAL {cfg.new_vendor_grace_days} DAY
        QUALIFY ROW_NUMBER() OVER (PARTITION BY vendor ORDER BY row_id) = 1
    """, "new_vendor_large")


# 9. ROUND AMOUNT. Large exact multiples of 1,000.
# Why: made-up amounts are often round. Weak on its own, because retainers and grants are too.
def round_amount(con, cfg: AnalysisConfig) -> pd.DataFrame:
    return _sql(con, f"""
        SELECT vendor, row_id, date, amount,
               'Exact multiple of ' || printf('%,.0f', {cfg.round_amount_unit}) AS detail
        FROM pay
        WHERE payee_type = 'Vendor' AND amount >= {cfg.round_amount_min} AND amount % {cfg.round_amount_unit} = 0
    """, "round_amount")


# 10. WEEKEND OR HOLIDAY. Payments dated when the office is normally closed.
# If the day was at least half as busy as a typical day, it was a normal payment run and is ignored.
# Why: the payment may have skipped the normal approval process.
def weekend_holiday(con, cfg: AnalysisConfig) -> pd.DataFrame:
    return _sql(con, f"""
        WITH daily AS (SELECT date, COUNT(*) AS n FROM pay GROUP BY date)
        SELECT vendor, row_id, date, amount,
               CASE WHEN is_holiday THEN 'Paid on a US federal holiday'
                    ELSE 'Paid on a ' || dayname(date) END AS detail
        FROM pay JOIN daily USING (date)
        WHERE (dayofweek(date) IN (0, 6) OR is_holiday)
          AND n < {cfg.normal_day_share} * (SELECT median(n) FROM daily)
    """, "weekend_holiday")


# 11. UNMATCHED CREDIT. Money back from a vendor with no payment of that amount in the last 90 days.
# Why: it may be a refund recorded against the wrong vendor, or recorded twice.
def negative_amount(con, cfg: AnalysisConfig) -> pd.DataFrame:
    return _sql(con, """
        SELECT vendor, row_id, date, amount,
               'Credit with no payment of ' || printf('%,.2f', -amount) || ' in the prior 90 days' AS detail
        FROM pay c
        WHERE payee_type = 'Vendor' AND amount < 0 AND NOT EXISTS (
            SELECT 1 FROM pay p
            WHERE p.vendor = c.vendor AND p.amount = -c.amount
              AND p.date BETWEEN c.date - INTERVAL 90 DAY AND c.date)
    """, "negative_amount")


SQL_TESTS: dict[str, Callable] = {
    "duplicate_exact": duplicate_exact,
    "duplicate_invoice": duplicate_invoice,
    "duplicate_near": duplicate_near,
    "duplicate_lookalike": duplicate_lookalike,
    "split_payment": split_payment,
    "vendor_outlier": vendor_outlier,
    "just_below_threshold": just_below_threshold,
    "new_vendor_large": new_vendor_large,
    "round_amount": round_amount,
    "weekend_holiday": weekend_holiday,
    "negative_amount": negative_amount,
}


# 12. SIMILAR VENDOR NAME. Two vendor names that are almost identical (found in vendors.py).
# Why: one vendor recorded twice can hide duplicate payments, or a look-alike fake vendor.
def name_variant(variants: pd.DataFrame) -> pd.DataFrame:
    if variants.empty:
        return _empty()
    groups = variants.groupby("cluster_id")["vendor"].apply(list)
    return pd.DataFrame({
        "test": "name_variant", "vendor": variants["vendor"], "row_id": None, "date": pd.NaT,
        "amount": variants["total"], "group_key": "NAME-" + variants["cluster_id"].astype(str),
        "detail": ["Similar to: " + "; ".join(v for v in groups[c] if v != name)[:300]
                   for c, name in zip(variants["cluster_id"], variants["vendor"])],
    })


# ------------------------------------------------------------------ runner


def connect(payments: pd.DataFrame, lines: pd.DataFrame | None = None,
            alike: pd.DataFrame | None = None) -> duckdb.DuckDBPyConnection:
    """Load the payments into an in-memory DuckDB, ready for the tests."""
    pay = payments.copy()
    years = pay["date"].dt.year
    holidays = USFederalHolidayCalendar().holidays(f"{years.min()}-01-01", f"{years.max()}-12-31")
    pay["is_holiday"] = pay["date"].isin(holidays)
    if "contract" not in pay:
        pay["contract"] = None
    pay["contract"] = pay["contract"].astype("string")
    if alike is None or alike.empty:
        alike = pd.DataFrame({"vendor": pd.Series(dtype="string"), "cluster_id": pd.Series(dtype="int64")})
    con = duckdb.connect()
    con.register("pay", pay)
    con.register("lines", pay.assign(payment_row=pay["row_id"]) if lines is None else lines)
    con.register("alike", alike[["vendor", "cluster_id"]])
    return con


def no_step(doing: str, result: str | None = None) -> None:
    """Used when nobody is watching the progress."""


def run_tests(payments: pd.DataFrame, lines: pd.DataFrame, variants: pd.DataFrame,
              cfg: AnalysisConfig, step: Callable = no_step) -> pd.DataFrame:
    if payments.empty:
        return _empty()
    con = connect(payments, lines, variants)
    frames = []
    for name in TEST_LABELS:
        step(f"Test: {TEST_SHORT[name]}")
        frames.append(SQL_TESTS[name](con, cfg) if name in SQL_TESTS else name_variant(variants))
        step(f"Test: {TEST_SHORT[name]}", f"{len(frames[-1]):,} flagged")
    con.close()
    frames = [f for f in frames if not f.empty]
    if not frames:
        return _empty()
    out = pd.concat([f.astype(object) for f in frames], ignore_index=True)
    out["row_id"] = pd.array(out["row_id"].astype(object).where(out["row_id"].notna(), None), dtype="Int64")
    out["amount"] = out["amount"].astype(float)
    out["date"] = pd.to_datetime(out["date"])
    for col in ("test", "vendor", "group_key", "detail"):
        out[col] = out[col].astype("string")
    # DuckDB does not promise an order, so sort: the same file must always give the same report.
    # One check can hold several repeated invoices. The largest comes first, and is the one the review list shows.
    out["test"] = pd.Categorical(out["test"], list(TEST_LABELS))
    out = out.sort_values(["test", "row_id", "vendor", "amount", "group_key", "detail"],
                          ascending=[True, True, True, False, True, True], ignore_index=True)
    return out.astype({"test": "string"})
