"""Turn file lines into payments.

City files list the *lines* of a payment: one check can cover several invoices
or accounts. The tests ask questions about payments ("was this paid twice?"),
so lines are added up first. Without this step, three lines on one check look
like three separate payments.
"""

from __future__ import annotations

import pandas as pd

TEXT_FIELDS = ["contract", "reference", "department", "payment_method", "description", "invoice_number"]


def combine_lines(lines: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Return (payments, lines). Each line gets the row_id of the payment it belongs to.

    A payment = same payment number, vendor and date. A file with no payment number
    is taken as one payment per row. The payment's row_id is its first line in the file.
    """
    lines = lines.copy()
    own_number = "row-" + lines["row_id"].astype(str)
    has_id = "payment_id" in lines
    number = lines["payment_id"].fillna(own_number) if has_id else own_number
    keys = [lines["vendor"], number, lines["date"]]
    lines["payment_row"] = lines.groupby(keys)["row_id"].transform("min")

    groups = lines.groupby("payment_row", sort=True)
    payments = lines[lines["row_id"] == lines["payment_row"]].set_index("payment_row").copy()
    payments["amount"] = groups["amount"].sum().round(2)
    payments["lines"] = groups.size()
    for col in TEXT_FIELDS:
        if col in payments:
            payments[col] = payments[col].mask(groups[col].nunique() > 1, "(several)")
    return payments.reset_index(drop=True), lines
