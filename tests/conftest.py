import pandas as pd
import pytest

from paysift import run_analysis
from paysift.checks import connect
from paysift.demo import DATASETS, load_raw


def make_pay(rows: list[dict]) -> pd.DataFrame:
    """Build a payments table from short dicts (vendor, amount, date, ...)."""
    df = pd.DataFrame(rows)
    df["date"] = pd.to_datetime(df["date"])
    df.insert(0, "row_id", range(1, len(df) + 1))
    df["vendor_raw"] = df["vendor"]
    if "payee_type" not in df:
        df["payee_type"] = "Vendor"
    if "first_seen" not in df:
        df["first_seen"] = df.groupby("vendor")["date"].transform("min")
    return df


@pytest.fixture(scope="session")
def synthetic():
    return run_analysis(load_raw("synthetic"), DATASETS["synthetic"].mapping, restrict_to_coverage=False)


@pytest.fixture
def run():
    """run(test_function, rows) -> the flags it raises."""
    def _run(test, rows, cfg):
        con = connect(make_pay(rows))
        try:
            return test(con, cfg)
        finally:
            con.close()
    return _run
