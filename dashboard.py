#!/usr/bin/env python3
import json
import pathlib
import sys

try:
    import streamlit as st
except Exception:
    print("Install streamlit: pip install streamlit", file=sys.stderr)
    raise

st.set_page_config(page_title="Spec-to-RTL Consistency Dashboard", layout="wide")
st.title("Spec-to-RTL Consistency Dashboard")

report_path = st.text_input("Report JSON path", value="report.json")
path = pathlib.Path(report_path)

if not path.exists():
    st.warning(f"Report not found: {path}")
    st.stop()

report = json.loads(path.read_text())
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
    st.subheader("Delta Analysis")
    st.json(report["delta"])
