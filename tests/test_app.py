"""Open the web app the way a user would and check that nothing breaks."""

from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from paysift.demo import DATASETS
from paysift.insights import plain_reasons

APP = str(Path(__file__).resolve().parents[1] / "streamlit_app.py")


def open_app(dataset):
    app = AppTest.from_file(APP, default_timeout=180).run()
    return app.radio(key="dataset").set_value(dataset).run()


def click(app, label):
    return next(b for b in app.button if b.label == label).click().run()


@pytest.mark.parametrize("dataset", list(DATASETS))
def test_every_dataset_runs_when_asked(dataset):
    app = open_app(dataset)
    assert not app.exception and app.header[0].value == DATASETS[dataset].title
    assert not app.tabs  # no results before the user starts the run
    click(app, "Run the 12 tests")
    assert not app.exception
    assert ("Known duplicates" in [t.label for t in app.tabs]) == DATASETS[dataset].known_duplicates


def test_results_are_kept_between_pages_and_settings_need_a_new_run():
    app = click(open_app("camas"), "Run the 12 tests")
    for page in ("How accurate is it?", "Upload your file"):
        app.radio(key="page").set_value(page).run()
        assert not app.exception and app.header[0].value == page and not app.tabs
    app.radio(key="page").set_value("Review payments").run()
    assert app.header[0].value == DATASETS["camas"].title and app.tabs and not app.warning

    app.number_input(key="set_approval_threshold").set_value(5000.0).run()
    assert "changed the settings" in app.warning[0].value
    click(app, "Run again")
    assert not app.exception and not app.warning and app.tabs


def test_every_flagged_vendor_has_a_plain_english_reason(synthetic):
    for row in synthetic.vendor_ranking.to_dict(orient="records"):
        reasons = plain_reasons(synthetic, row["vendor"])
        assert len(reasons) == row["tests_triggered"]
        assert not any("{" in r or "1 payment were" in r for r in reasons)
