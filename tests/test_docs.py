"""The numbers in the README must match the generated results."""

import json
from pathlib import Path

from paysift.insights import money

ROOT = Path(__file__).resolve().parents[1]


def _load(name):
    return json.loads((ROOT / "results" / name).read_text())


def test_readme_numbers_match_the_results():
    readme = (ROOT / "README.md").read_text()
    s, v = _load("findings_chicago.json")["summary"], _load("validation.json")
    real = _load("real_duplicates.json")
    first, last = v["splits"][0], v["splits"][-1]
    vendor_flagged = s["amount_flagged"] - s["amount_flagged_institutions"]
    vendor_paid = s["total_paid"] - s["institution_paid"]
    expected = [
        f"found {real['found']} of the {real['both']} confirmed duplicates",
        f"{s['payments_analysed']:,}", money(s["total_paid"]),
        f"{s['payments_flagged']:,} ({s['pct_payments_flagged']}%)",
        f"{money(vendor_flagged)} of {money(vendor_paid)}",
        f"{v['ledgers']} made-up ledgers with {v['planted']:,} planted",
        f"{v['review_list']['precision']:.0%} of the review",
        f"{s['payments_several_signals']:,} were flagged by several tests",
        f"{v['review_list']['several_precision']:.0%} of the payments flagged by several tests",
        f"{v['review_list']['base_rate']:.1%} for picking at random", f"found {v['review_list']['recall']:.0%} of",
        f"from {first['false_alarms']:,} to {last['false_alarms']:,}",
        f"{last['recall']:.0%} of planted splits instead of {first['recall']:.0%}",
    ]
    assert [e for e in expected if e not in readme] == []
