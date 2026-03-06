#!/usr/bin/env python3
from __future__ import annotations

import json
import pathlib
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Iterable, List


@dataclass
class RunPaths:
    run_id: str
    root: pathlib.Path
    inputs: pathlib.Path
    outputs: pathlib.Path


class RunStore:
    def __init__(self, base_dir: pathlib.Path) -> None:
        self.base_dir = base_dir
        self.base_dir.mkdir(parents=True, exist_ok=True)

    def create(self) -> RunPaths:
        run_id = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ") + "-" + uuid.uuid4().hex[:8]
        root = self.base_dir / run_id
        inputs = root / "inputs"
        outputs = root / "outputs"
        inputs.mkdir(parents=True, exist_ok=True)
        outputs.mkdir(parents=True, exist_ok=True)
        return RunPaths(run_id=run_id, root=root, inputs=inputs, outputs=outputs)

    def run_dir(self, run_id: str) -> pathlib.Path:
        return self.base_dir / run_id

    def write_json(self, run_id: str, name: str, payload: dict) -> pathlib.Path:
        out = self.run_dir(run_id) / "outputs" / name
        out.write_text(json.dumps(payload, indent=2))
        return out

    def write_text(self, run_id: str, name: str, text: str) -> pathlib.Path:
        out = self.run_dir(run_id) / "outputs" / name
        out.write_text(text)
        return out

    def list_runs(self) -> List[str]:
        if not self.base_dir.exists():
            return []
        return sorted([p.name for p in self.base_dir.iterdir() if p.is_dir()], reverse=True)


def safe_filename(name: str, fallback: str) -> str:
    candidate = pathlib.Path(name or fallback).name
    if not candidate:
        candidate = fallback
    return candidate.replace("..", "_")


def validate_extension(path: pathlib.Path, allowed_suffixes: Iterable[str], label: str) -> None:
    if path.suffix.lower() not in set(allowed_suffixes):
        raise ValueError(f"Invalid {label} file extension: {path.name}")
