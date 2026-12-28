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
    app.radio(key="dataset").set_value(dataset).run()
    assert not app.exception
    assert app.header[0].value == DATASETS[dataset].title


def test_pages_are_separate_and_the_dataset_choice_is_kept():
    app = AppTest.from_file(APP, default_timeout=60).run()
    app.radio(key="dataset").set_value("camas").run()
    assert "Known duplicates" in [t.label for t in app.tabs]
    for page in ("How accurate is it?", "Upload your file"):
        app.radio(key="page").set_value(page).run()
        assert not app.exception and app.header[0].value == page and not app.tabs
    app.radio(key="page").set_value("Review payments").run()
    assert app.header[0].value == DATASETS["camas"].title


def test_every_flagged_vendor_has_a_plain_english_reason():
    result = load_result(RESULTS_DIR / "synthetic")
    for row in result.vendor_ranking.to_dict(orient="records"):
        reasons = plain_reasons(result, row["vendor"])
        assert len(reasons) == row["tests_triggered"]
        assert not any("{" in r or "1 payment were" in r for r in reasons)
