#!/usr/bin/env python3
from __future__ import annotations

import json
from typing import Any, Dict, Optional

import requests
import streamlit as st

st.set_page_config(page_title="Spec-to-RTL App", layout="wide")
st.title("Spec-to-RTL Consistency App")

api_base = st.sidebar.text_input("API Base URL", value="http://127.0.0.1:8000")
mode = st.sidebar.radio("Mode", ["Run Check", "Run Delta"])
clk = st.sidebar.text_input("Clock", value="clk")
rst_n = st.sidebar.text_input("Reset (active-low)", value="rst_n")
use_yosys = st.sidebar.checkbox("Use Yosys (if installed)", value=False)


def render_report(report: Dict[str, Any]) -> None:
    summary = report.get("summary", {})
    c1, c2, c3 = st.columns(3)
    c1.metric("PASS", summary.get("PASS", 0))
    c2.metric("UNKNOWN", summary.get("UNKNOWN", 0))
    c3.metric("FAIL", summary.get("FAIL", 0))

    st.subheader("RTL Structure")
    st.json(report.get("rtl_structure", {}))

    st.subheader("Requirement Results")
    rows = report.get("results", [])
    if rows:
        st.dataframe(rows, use_container_width=True)

    if "delta" in report:
        st.subheader("Delta")
        st.json(report["delta"])


def run_request(url: str, files: list, data: dict) -> Optional[dict]:
    try:
        r = requests.post(url, files=files, data=data, timeout=120)
    except Exception as e:
        st.error(f"API request failed: {e}")
        return None

    if r.status_code >= 300:
        try:
            detail = r.json().get("detail", r.text)
        except Exception:
            detail = r.text
        st.error(f"API error: {detail}")
        return None

    return r.json()


spec = st.file_uploader("Spec (.pdf/.txt/.md/.rst)", type=["pdf", "txt", "md", "rst"])
rtl_new = st.file_uploader("RTL New (.sv/.v)", type=["sv", "v"], accept_multiple_files=True)

rtl_old = []
if mode == "Run Delta":
    rtl_old = st.file_uploader("RTL Old (.sv/.v)", type=["sv", "v"], accept_multiple_files=True)

if st.button(mode):
    if spec is None:
        st.warning("Upload a spec file.")
        st.stop()
    if not rtl_new:
        st.warning("Upload at least one new RTL file.")
        st.stop()
    if mode == "Run Delta" and not rtl_old:
        st.warning("Upload at least one old RTL file.")
        st.stop()

    files = [("spec", (spec.name, spec.getvalue(), "application/octet-stream"))]
    for f in rtl_new:
        files.append(("rtl_files" if mode == "Run Check" else "rtl_new_files", (f.name, f.getvalue(), "application/octet-stream")))
    if mode == "Run Delta":
        for f in rtl_old:
            files.append(("rtl_old_files", (f.name, f.getvalue(), "application/octet-stream")))

    payload = {
        "clk": clk,
        "rst_n": rst_n,
        "use_yosys": str(use_yosys).lower(),
    }

    endpoint = "/run-check" if mode == "Run Check" else "/run-delta"
    out = run_request(f"{api_base.rstrip('/')}{endpoint}", files=files, data=payload)
    if not out:
        st.stop()

    st.success(f"Run completed: {out['run_id']}")
    report = out.get("report", {})
    render_report(report)

    st.subheader("Downloads")
    report_json = json.dumps(report, indent=2)
    st.download_button("Download report.json", data=report_json, file_name="report.json", mime="application/json")

    assertions_url = f"{api_base.rstrip('/')}{out['downloads']['assertions']}"
    try:
        a_resp = requests.get(assertions_url, timeout=30)
        if a_resp.status_code < 300:
            st.download_button("Download assertions.sv", data=a_resp.text, file_name="assertions.sv", mime="text/plain")
    except Exception:
        pass

st.subheader("Recent Runs")
try:
    rr = requests.get(f"{api_base.rstrip('/')}/runs", timeout=10)
    if rr.status_code < 300:
        runs = rr.json().get("runs", [])[:20]
        st.write(runs)
except Exception:
    st.caption("API not reachable yet. Start backend with: uvicorn api:app --reload")
