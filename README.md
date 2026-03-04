# Spec to RTL Consistency Checker (NLP + Formal)

Expanded starter aligned to your architecture notes:
- NLP requirement extraction and classification
- RTL structural analysis (modules/signals/always/case/dependency)
- Exact + fuzzy requirement-to-signal mapping
- SVA generation for formal proof
- Confidence scoring and traceable JSON report
- Delta analysis for RTL v1 vs v2
- Optional dashboard (Streamlit)

## Files

- `spec_rtl_checker.py`: Main CLI checker
- `dashboard.py`: Optional Streamlit dashboard
- `examples/spec.txt`: Example natural-language spec
- `examples/rtl.sv`: Newer RTL
- `examples/rtl_old.sv`: Older RTL for delta demo

## Run: Consistency Check

```bash
./spec_rtl_checker.py \
  --spec examples/spec.txt \
  --rtl examples/rtl.sv \
  --out examples/report.json \
  --formal-out examples/assertions.sv \
  --print
```

## Run: Delta Check (Old vs New RTL)

```bash
./spec_rtl_checker.py \
  --spec examples/spec.txt \
  --rtl-old examples/rtl_old.sv \
  --rtl examples/rtl.sv \
  --out examples/report_delta.json \
  --formal-out examples/assertions.sv \
  --print
```

## Optional: Yosys-assisted parse

```bash
./spec_rtl_checker.py --spec examples/spec.txt --rtl examples/rtl.sv --use-yosys
```

If `yosys` is unavailable, the tool continues with regex-based structural parsing.

## Optional: Dashboard

```bash
streamlit run dashboard.py
```

Set report path in the UI (`report.json` by default).

## Supported Requirement Sentence Patterns

- `When rst_n is low, valid shall be low.`
- `If req && ready, then grant shall be high.`
- `If req && ready, then grant shall be high in next cycle.`
- `ack shall never be high when busy is low.`
- `grant shall be high only when req is high.`

## Notes

- `UNKNOWN` means heuristic evidence is partial; use generated SVA in formal tools for proof.
- PDF specs are supported when either `pymupdf` or `pdfplumber` is installed.
