"""Run PaySift on every bundled dataset, save results for the app and write findings.

    python scripts/run_real.py

Writes data/demo/results/<dataset>/ (loaded by the app) and
results/findings_<dataset>.md + .json (quoted in the README).
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import pandas as pd  # noqa: E402

from paysift import AnalysisConfig, run_analysis  # noqa: E402
from paysift.demo import DATASETS, RESULTS_DIR, load_raw, save_result  # noqa: E402
from paysift.insights import findings_markdown, headline_findings, test_summary  # noqa: E402

# Fixed "today" so re-running on the same snapshot gives the same output.
SNAPSHOT_DATE = pd.Timestamp("2026-12-04")


def main(keys: list[str] | None = None) -> None:
    for key in keys or list(DATASETS):
        ds = DATASETS[key]
        raw = load_raw(key)
        result = run_analysis(raw, ds.mapping, AnalysisConfig(),
                              restrict_to_coverage=key != "synthetic", today=SNAPSHOT_DATE)
        save_result(result, RESULTS_DIR / key)
        md = findings_markdown(result, f"Findings: {ds.title}", f"Source: {ds.source}\n\n{ds.notes}")
        (ROOT / "results" / f"findings_{key}.md").write_text(md)
        summary = {k: (str(v) if isinstance(v, pd.Timestamp) else v) for k, v in result.summary.items()}
        (ROOT / "results" / f"findings_{key}.json").write_text(json.dumps({
            "summary": summary, "headlines": headline_findings(result),
            "tests": test_summary(result).to_dict(orient="records"),
            "priority_counts": result.vendor_ranking["priority"].value_counts().to_dict(),
            "timings": result.timings,
        }, indent=2, default=str))
        print(f"\n=== {ds.title} ({result.timings['total']}s)")
        for h in headline_findings(result):
            print(" -", h)


if __name__ == "__main__":
    main(sys.argv[1:] or None)
