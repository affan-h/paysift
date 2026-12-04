import sys
from pathlib import Path

import duckdb
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from paysift.checks import prepare_pay  # noqa: E402


def make_pay(rows: list[dict]) -> pd.DataFrame:
    """Build an analysed-payments frame from short dicts (vendor, amount, date, ...)."""
    df = pd.DataFrame(rows)
    df["date"] = pd.to_datetime(df["date"])
    df.insert(0, "row_id", range(1, len(df) + 1))
    if "vendor_raw" not in df:
        df["vendor_raw"] = df["vendor"]
    return prepare_pay(df)


@pytest.fixture
def con_for():
    cons = []

    def _make(pay: pd.DataFrame):
        con = duckdb.connect()
        con.register("pay", pay)
        cons.append(con)
        return con

    yield _make
    for c in cons:
        c.close()
