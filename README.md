# Spec-to-RTL Consistency App (NLP + Formal)

This project provides both:
- CLI checker (`spec_rtl_checker.py`)
- Web app stack: FastAPI backend (`api.py`) + Streamlit frontend (`dashboard.py`)

## Architecture

1. Spec ingestion (`.txt/.md/.rst/.pdf`)
2. NLP requirement extraction and classification
3. RTL structural analysis (modules/signals/always/case/dependencies)
4. Requirement-to-RTL mapping (exact + fuzzy)
5. SVA generation
6. Confidence scoring and report generation
7. Delta analysis (`rtl_old` vs `rtl_new`)

## Setup

```bash
cd /Users/mirudhulam/Documents/Playground
python3 -m pip install -r requirements.txt
```

## Run CLI

```bash
./spec_rtl_checker.py \
  --spec examples/spec.txt \
  --rtl examples/rtl.sv \
  --out examples/report.json \
  --formal-out examples/assertions.sv \
  --print
```

Delta mode:

```bash
./spec_rtl_checker.py \
  --spec examples/spec.txt \
  --rtl-old examples/rtl_old.sv \
  --rtl examples/rtl.sv \
  --out examples/report_delta.json \
  --formal-out examples/assertions.sv \
  --print
```

## Run App

Terminal 1 (backend):

```bash
cd /Users/mirudhulam/Documents/Playground
uvicorn api:app --reload
```

Terminal 2 (frontend):

```bash
cd /Users/mirudhulam/Documents/Playground
streamlit run dashboard.py
```

Then in the UI:
1. Keep API URL as `http://127.0.0.1:8000`
2. Upload your spec (`.pdf` or `.txt`)
3. Upload RTL new files (`.sv/.v`)
4. Optional: switch to `Run Delta` and upload old RTL files
5. Click run, then download `report.json` and `assertions.sv`

## API Endpoints

- `GET /health`
- `GET /runs`
- `GET /report/{run_id}`
- `GET /assertions/{run_id}`
- `POST /run-check` (multipart: `spec`, `rtl_files[]`, `clk`, `rst_n`, `use_yosys`)
- `POST /run-delta` (multipart: `spec`, `rtl_new_files[]`, `rtl_old_files[]`, `clk`, `rst_n`, `use_yosys`)

## Project Files

- `spec_rtl_checker.py`: Core analysis engine + CLI
- `api.py`: FastAPI backend
- `run_store.py`: Per-run storage manager
- `dashboard.py`: Streamlit frontend
- `runs/`: Generated app runs (created at runtime)
- `examples/`: Sample spec/RTL/report files
