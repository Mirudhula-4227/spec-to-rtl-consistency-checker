#!/usr/bin/env python3
from __future__ import annotations

import pathlib
from typing import List

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, PlainTextResponse

from run_store import RunStore, safe_filename, validate_extension
from spec_rtl_checker import delta_analysis, run_check_with_formal

BASE_DIR = pathlib.Path(__file__).resolve().parent
RUNS_DIR = BASE_DIR / "runs"
store = RunStore(RUNS_DIR)

app = FastAPI(title="Spec-to-RTL Consistency API", version="1.0.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


def _save_upload(upload: UploadFile, dst: pathlib.Path) -> pathlib.Path:
    data = upload.file.read()
    dst.write_bytes(data)
    return dst


@app.get("/health")
def health() -> dict:
    return {"ok": True}


@app.get("/runs")
def list_runs() -> dict:
    return {"runs": store.list_runs()}


@app.get("/report/{run_id}")
def get_report(run_id: str) -> JSONResponse:
    p = RUNS_DIR / run_id / "outputs" / "report.json"
    if not p.exists():
        raise HTTPException(status_code=404, detail="Report not found")
    return JSONResponse(content=__import__("json").loads(p.read_text()))


@app.get("/assertions/{run_id}")
def get_assertions(run_id: str) -> PlainTextResponse:
    p = RUNS_DIR / run_id / "outputs" / "assertions.sv"
    if not p.exists():
        raise HTTPException(status_code=404, detail="assertions.sv not found")
    return PlainTextResponse(content=p.read_text())


@app.post("/run-check")
def run_check_api(
    spec: UploadFile = File(...),
    rtl_files: List[UploadFile] = File(...),
    clk: str = Form("clk"),
    rst_n: str = Form("rst_n"),
    use_yosys: bool = Form(False),
) -> dict:
    run = store.create()

    try:
        spec_name = safe_filename(spec.filename or "spec.txt", "spec.txt")
        spec_path = _save_upload(spec, run.inputs / spec_name)
        validate_extension(spec_path, {".pdf", ".txt", ".md", ".rst"}, "spec")

        rtl_paths: List[pathlib.Path] = []
        for i, rtl in enumerate(rtl_files, start=1):
            rtl_name = safe_filename(rtl.filename or f"rtl_{i}.sv", f"rtl_{i}.sv")
            rtl_path = _save_upload(rtl, run.inputs / rtl_name)
            validate_extension(rtl_path, {".sv", ".v"}, "rtl")
            rtl_paths.append(rtl_path)

        report, formal = run_check_with_formal(spec_path, rtl_paths, clk=clk, rst_n=rst_n, use_yosys=use_yosys)
        store.write_json(run.run_id, "report.json", report)
        store.write_text(run.run_id, "assertions.sv", formal)

        return {
            "run_id": run.run_id,
            "report": report,
            "downloads": {
                "report": f"/report/{run.run_id}",
                "assertions": f"/assertions/{run.run_id}",
            },
        }
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.post("/run-delta")
def run_delta_api(
    spec: UploadFile = File(...),
    rtl_new_files: List[UploadFile] = File(...),
    rtl_old_files: List[UploadFile] = File(...),
    clk: str = Form("clk"),
    rst_n: str = Form("rst_n"),
    use_yosys: bool = Form(False),
) -> dict:
    run = store.create()

    try:
        spec_name = safe_filename(spec.filename or "spec.txt", "spec.txt")
        spec_path = _save_upload(spec, run.inputs / spec_name)
        validate_extension(spec_path, {".pdf", ".txt", ".md", ".rst"}, "spec")

        rtl_new_paths: List[pathlib.Path] = []
        for i, rtl in enumerate(rtl_new_files, start=1):
            rtl_name = safe_filename(rtl.filename or f"rtl_new_{i}.sv", f"rtl_new_{i}.sv")
            rtl_path = _save_upload(rtl, run.inputs / rtl_name)
            validate_extension(rtl_path, {".sv", ".v"}, "rtl_new")
            rtl_new_paths.append(rtl_path)

        rtl_old_paths: List[pathlib.Path] = []
        for i, rtl in enumerate(rtl_old_files, start=1):
            rtl_name = safe_filename(rtl.filename or f"rtl_old_{i}.sv", f"rtl_old_{i}.sv")
            rtl_path = _save_upload(rtl, run.inputs / rtl_name)
            validate_extension(rtl_path, {".sv", ".v"}, "rtl_old")
            rtl_old_paths.append(rtl_path)

        new_report, formal = run_check_with_formal(spec_path, rtl_new_paths, clk=clk, rst_n=rst_n, use_yosys=use_yosys)
        old_report, _ = run_check_with_formal(spec_path, rtl_old_paths, clk=clk, rst_n=rst_n, use_yosys=use_yosys)

        new_report["delta"] = delta_analysis(old_report, new_report)
        new_report["delta"]["baseline_rtl"] = [str(p) for p in rtl_old_paths]

        store.write_json(run.run_id, "report.json", new_report)
        store.write_text(run.run_id, "assertions.sv", formal)

        return {
            "run_id": run.run_id,
            "report": new_report,
            "downloads": {
                "report": f"/report/{run.run_id}",
                "assertions": f"/assertions/{run.run_id}",
            },
        }
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))
