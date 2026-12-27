"""Open the web app the way a user would and check that nothing breaks."""

from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from paysift.demo import DATASETS, RESULTS_DIR, load_result
from paysift.insights import plain_reasons

APP = str(Path(__file__).resolve().parents[1] / "streamlit_app.py")


@pytest.mark.parametrize("dataset", list(DATASETS))
def test_every_dataset_opens(dataset):
    app = AppTest.from_file(APP, default_timeout=60).run()
    app.sidebar.radio[0].set_value(dataset).run()
    assert not app.exception
    assert app.header[0].value == DATASETS[dataset].title


def test_every_flagged_vendor_has_a_plain_english_reason():
    result = load_result(RESULTS_DIR / "synthetic")
    for row in result.vendor_ranking.to_dict(orient="records"):
        reasons = plain_reasons(result, row["vendor"])
        assert len(reasons) == row["tests_triggered"]
        assert not any("{" in r or "1 payment were" in r for r in reasons)
