"""PaySift REST API: the same engine as the web app, for other systems to call.

    uvicorn api.main:app --reload
    curl -F "file=@payments.csv" "http://127.0.0.1:8000/analyze?approval_threshold=5000"

Endpoints
    GET  /health            liveness check
    POST /analyze           JSON summary, data quality, top vendors and exceptions
    POST /analyze/excel     the auditor workbook (.xlsx)
"""

from __future__ import annotations

import json

import pandas as pd
from fastapi import FastAPI, File, Form, HTTPException, Query, UploadFile
from fastapi.responses import Response

from paysift import AnalysisConfig, __version__, run_analysis
from paysift.export import build_workbook
from paysift.files import read_table
from paysift.insights import headline_findings, test_summary
from paysift.mapping import suggest_mapping

app = FastAPI(title="PaySift API", version=__version__,
              description="Payment risk analytics: exceptions for review, never conclusions of fraud.")

MAX_BYTES = 50 * 1024 * 1024


def _read(upload: UploadFile) -> pd.DataFrame:
    data = upload.file.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise HTTPException(413, "File larger than 50 MB")
    try:
        return read_table(upload.filename or "", data)
    except ValueError as error:
        raise HTTPException(400, f"Could not read file: {error}") from error


def _run(upload: UploadFile, mapping: str | None, approval_threshold: float, restrict: bool):
    raw = _read(upload)
    if mapping:
        try:
            m = json.loads(mapping)
        except json.JSONDecodeError as exc:
            raise HTTPException(400, "mapping must be JSON, e.g. {\"vendor\": \"Payee\"}") from exc
        if not isinstance(m, dict) or not all(isinstance(c, str) for c in m.values()):
            raise HTTPException(422, "mapping must be an object of field: column name")
    else:
        sug = suggest_mapping(raw)
        if sug.missing_required:
            raise HTTPException(422, {"error": "Could not find required columns", "missing": sug.missing_required,
                                      "columns": list(map(str, raw.columns))})
        m = sug.mapping
    try:
        return run_analysis(raw, m, AnalysisConfig(approval_threshold=approval_threshold),
                            restrict_to_coverage=restrict)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@app.get("/health")
def health():
    return {"status": "ok", "version": __version__}


@app.post("/analyze")
def analyze(
    file: UploadFile = File(...),
    mapping: str | None = Form(None, description="Optional JSON {standard_field: column}"),
    approval_threshold: float = Query(10_000, gt=0),
    restrict_to_coverage: bool = Query(True),
    top: int = Query(50, ge=1, le=1000),
):
    r = _run(file, mapping, approval_threshold, restrict_to_coverage)
    summary = {k: (str(v) if isinstance(v, pd.Timestamp) else v) for k, v in r.summary.items()}
    top_vendors = r.vendor_ranking.head(top)
    exc = r.exceptions[r.exceptions["vendor"].isin(top_vendors["vendor"])].copy()
    exc["date"] = exc["date"].dt.strftime("%Y-%m-%d")
    return {
        "mapping": r.mapping,
        "summary": summary,
        "headline_findings": headline_findings(r),
        "data_quality": r.data_quality.to_dict(orient="records"),
        "tests": json.loads(test_summary(r).to_json(orient="records")),
        "top_vendors": json.loads(top_vendors.to_json(orient="records")),
        "exceptions_for_top_vendors": json.loads(exc.to_json(orient="records")),
    }


@app.post("/analyze/excel")
def analyze_excel(
    file: UploadFile = File(...),
    mapping: str | None = Form(None),
    approval_threshold: float = Query(10_000, gt=0),
    restrict_to_coverage: bool = Query(True),
):
    r = _run(file, mapping, approval_threshold, restrict_to_coverage)
    return Response(build_workbook(r, "PaySift review"),
                    media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition": 'attachment; filename="paysift_review.xlsx"'})
