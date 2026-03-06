#!/usr/bin/env python3
"""
Spec-to-RTL Consistency Checker (NLP + Formal)

Expanded architecture:
1) Spec ingestion (TXT/PDF with cleanup)
2) Requirement extraction + classification
3) RTL structural analysis (module/signal/always/case/dependency graph)
4) Requirement-to-RTL matching (exact + fuzzy)
5) Formal property generation (SVA)
6) Confidence scoring + report
7) Delta analysis (RTL v1 vs v2)
"""

from __future__ import annotations

import argparse
import dataclasses
import difflib
import json
import pathlib
import re
import subprocess
import sys
import tempfile
from collections import Counter, defaultdict
from typing import Dict, List, Optional, Set, Tuple


@dataclasses.dataclass
class Requirement:
    req_id: str
    text: str
    kind: str
    condition: str
    signal: str
    value: str
    next_cycle: bool = False
    category: str = "logic"


@dataclasses.dataclass
class CheckResult:
    req: Requirement
    status: str
    evidence: str
    generated_sva: str
    mapped_signal: str
    mapping_score: float
    confidence: float


@dataclasses.dataclass
class RTLInfo:
    raw_text: str
    norm_text: str
    modules: List[str]
    signals: Set[str]
    always_blocks: List[str]
    case_count: int
    assignment_targets: Dict[str, List[str]]
    dependency_edges: List[Tuple[str, str]]


def normalize_expr(expr: str) -> str:
    expr = expr.strip()
    expr = re.sub(r"\s+", " ", expr)
    expr = expr.replace("&&", " and ").replace("||", " or ")
    expr = re.sub(r"\bhigh\b", "1", expr, flags=re.IGNORECASE)
    expr = re.sub(r"\blow\b", "0", expr, flags=re.IGNORECASE)
    expr = expr.replace("== 1", "").replace("==1", "")
    expr = expr.replace("== 0", "==0")
    return expr.strip()


def normalize_rtl_text(rtl_text: str) -> str:
    t = rtl_text.lower()
    t = re.sub(r"//.*", "", t)
    t = re.sub(r"/\*.*?\*/", "", t, flags=re.DOTALL)
    t = re.sub(r"\s+", " ", t)
    return t


def extract_pdf_text(path: pathlib.Path) -> str:
    # Tries PyMuPDF first, then pdfplumber.
    try:
        import fitz  # type: ignore

        text_pages: List[str] = []
        doc = fitz.open(str(path))
        for i in range(len(doc)):
            text_pages.append(doc[i].get_text("text"))
        return "\n\n".join(text_pages)
    except Exception:
        pass

    try:
        import pdfplumber  # type: ignore

        text_pages = []
        with pdfplumber.open(str(path)) as pdf:
            for p in pdf.pages:
                text_pages.append(p.extract_text() or "")
        return "\n\n".join(text_pages)
    except Exception:
        pass

    raise RuntimeError(
        "Unable to parse PDF spec. Install either PyMuPDF (`pip install pymupdf`) or pdfplumber (`pip install pdfplumber`)."
    )


def clean_spec_text(text: str) -> str:
    lines = [re.sub(r"\s+", " ", x).strip() for x in text.splitlines()]
    lines = [x for x in lines if x]
    if not lines:
        return ""

    # Remove lines that repeat very frequently (header/footer heuristic).
    freq = Counter(lines)
    common = {line for line, count in freq.items() if count >= 4 and len(line) <= 120}
    cleaned = [x for x in lines if x not in common]
    return "\n".join(cleaned)


def load_spec_text(spec_path: pathlib.Path) -> str:
    if not spec_path.exists():
        raise FileNotFoundError(f"Spec file not found: {spec_path}")

    suffix = spec_path.suffix.lower()
    if suffix in {".txt", ".md", ".rst"}:
        return clean_spec_text(spec_path.read_text(errors="ignore"))

    if suffix == ".pdf":
        return clean_spec_text(extract_pdf_text(spec_path))

    # Fallback: treat as text.
    return clean_spec_text(spec_path.read_text(errors="ignore"))


def split_req_line(line: str, default_idx: int) -> Tuple[str, str]:
    m = re.match(r"^\s*([A-Za-z0-9_\-]+)\s*[:\-]\s*(.+)$", line)
    if m:
        return m.group(1), m.group(2).strip()
    return f"REQ_{default_idx:03d}", line.strip()


def infer_category(text: str) -> str:
    t = text.lower()
    if "fsm" in t or "state" in t:
        return "fsm"
    if any(x in t for x in ["within", "cycle", "latency", "timeout"]):
        return "timing"
    if any(x in t for x in ["protocol", "handshake", "ready", "valid"]):
        return "protocol"
    if any(x in t for x in ["range", "limit", "overflow", "underflow"]):
        return "range"
    return "logic"


def parse_requirement_line(req_id: str, text: str) -> Optional[Requirement]:
    t = text.strip()

    # Pattern: When rst_n is low, valid shall be low.
    p1 = re.match(
        r"(?i)^when\s+(.+?)\s+is\s+(high|low|1|0)\s*,\s*([A-Za-z_][A-Za-z0-9_$]*)\s+(shall|must)\s+be\s+(high|low|1|0)\s*\.?$",
        t,
    )
    if p1:
        cond_sig, cond_val, out_sig, _, out_val = p1.groups()
        cond = f"{cond_sig.strip()} == {1 if cond_val.lower() in ('high', '1') else 0}"
        val = "1" if out_val.lower() in ("high", "1") else "0"
        return Requirement(req_id, t, "reset_force", cond, out_sig, val, category=infer_category(t))

    # Pattern: If req && ready, then grant shall be high in next cycle.
    p2 = re.match(
        r"(?i)^if\s+(.+?)\s*,?\s*then\s+([A-Za-z_][A-Za-z0-9_$]*)\s+(shall|must)\s+be\s+(high|low|1|0)(\s+in\s+next\s+cycle)?\s*\.?$",
        t,
    )
    if p2:
        cond, out_sig, _, out_val, next_cycle = p2.groups()
        val = "1" if out_val.lower() in ("high", "1") else "0"
        return Requirement(
            req_id,
            t,
            "implication",
            normalize_expr(cond),
            out_sig,
            val,
            next_cycle=bool(next_cycle),
            category=infer_category(t),
        )

    # Pattern: ack shall never be high when busy is low.
    p3 = re.match(
        r"(?i)^([A-Za-z_][A-Za-z0-9_$]*)\s+(shall|must)\s+never\s+be\s+(high|low|1|0)\s+when\s+(.+?)\s+is\s+(high|low|1|0)\s*\.?$",
        t,
    )
    if p3:
        sig, _, sigv, cond_sig, cond_val = p3.groups()
        target_v = "1" if sigv.lower() in ("high", "1") else "0"
        cval = "1" if cond_val.lower() in ("high", "1") else "0"
        cond = f"{cond_sig} == {cval}"
        return Requirement(req_id, t, "never", cond, sig, target_v, category=infer_category(t))

    # Pattern: grant shall be high only when req is high.
    p4 = re.match(
        r"(?i)^([A-Za-z_][A-Za-z0-9_$]*)\s+(shall|must)\s+be\s+(high|low|1|0)\s+only\s+when\s+(.+?)\s+is\s+(high|low|1|0)\s*\.?$",
        t,
    )
    if p4:
        sig, _, sigv, cond_sig, cond_val = p4.groups()
        target_v = "1" if sigv.lower() in ("high", "1") else "0"
        cval = "1" if cond_val.lower() in ("high", "1") else "0"
        cond = f"{cond_sig} == {cval}"
        return Requirement(req_id, t, "only_when", cond, sig, target_v, category=infer_category(t))

    return None


def parse_spec(spec_text: str) -> Tuple[List[Requirement], List[str]]:
    requirements: List[Requirement] = []
    ignored: List[str] = []
    idx = 1

    for raw in spec_text.splitlines():
        line = raw.strip()
        if not line:
            continue
        if line.startswith("#"):
            continue
        if len(line.split()) < 4:
            continue

        req_id, text = split_req_line(line, idx)
        req = parse_requirement_line(req_id, text)
        if req:
            requirements.append(req)
            idx += 1
        else:
            ignored.append(line)

    return requirements, ignored


def load_rtl_text(paths: List[pathlib.Path]) -> str:
    chunks: List[str] = []
    for p in paths:
        if not p.exists():
            raise FileNotFoundError(f"RTL file not found: {p}")
        chunks.append(p.read_text(errors="ignore"))
    return "\n".join(chunks)


def parse_signal_decls(rtl_text: str) -> Set[str]:
    signals: Set[str] = set()
    # input/output/inout + reg/wire/logic semicolon forms.
    decl_pat = re.compile(
        r"\b(?:input|output|inout|wire|reg|logic)\b\s*(?:signed\s*)?(?:\[[^\]]+\]\s*)?([^;]+);",
        flags=re.IGNORECASE,
    )
    for m in decl_pat.finditer(rtl_text):
        tail = m.group(1)
        for item in tail.split(","):
            token = item.strip()
            token = re.sub(r"\s*=.*$", "", token)
            token = token.split()[-1] if token else ""
            if re.match(r"^[A-Za-z_][A-Za-z0-9_$]*$", token):
                signals.add(token.lower())

    # ANSI port-list lines inside module header (comma-terminated).
    port_line_pat = re.compile(
        r"^\s*(?:input|output|inout)\b\s*(?:logic|wire|reg)?\s*(?:signed\s*)?(?:\[[^\]]+\]\s*)?(.+?)\s*(?:,|\)|$)",
        flags=re.IGNORECASE | re.MULTILINE,
    )
    for m in port_line_pat.finditer(rtl_text):
        tail = m.group(1)
        for item in tail.split(","):
            token = item.strip()
            token = re.sub(r"\s*=.*$", "", token)
            parts = token.split()
            token = parts[-1] if parts else ""
            if re.match(r"^[A-Za-z_][A-Za-z0-9_$]*$", token):
                signals.add(token.lower())
    return signals


def parse_assignment_map(norm_rtl: str) -> Dict[str, List[str]]:
    amap: Dict[str, List[str]] = defaultdict(list)
    for m in re.finditer(r"\b([a-z_][a-z0-9_$]*)\s*(<=|=)\s*([^;]+);", norm_rtl):
        lhs = m.group(1)
        rhs = m.group(3).strip()
        amap[lhs].append(rhs)
    return dict(amap)


def build_dependency_edges(assignment_targets: Dict[str, List[str]], signals: Set[str]) -> List[Tuple[str, str]]:
    edges: Set[Tuple[str, str]] = set()
    for lhs, rhs_list in assignment_targets.items():
        for rhs in rhs_list:
            refs = set(re.findall(r"\b([a-z_][a-z0-9_$]*)\b", rhs))
            for ref in refs:
                if ref in signals and ref != lhs:
                    edges.add((ref, lhs))
    return sorted(edges)


def parse_rtl(paths: List[pathlib.Path], use_yosys: bool = False) -> RTLInfo:
    raw = load_rtl_text(paths)
    norm = normalize_rtl_text(raw)

    modules = [m.lower() for m in re.findall(r"\bmodule\s+([a-z_][a-z0-9_$]*)", raw, flags=re.IGNORECASE)]
    signals = parse_signal_decls(raw)
    always_blocks = re.findall(r"\balways(?:_ff|_comb|_latch)?\s*@\s*\([^\)]*\)", raw, flags=re.IGNORECASE)
    case_count = len(re.findall(r"\bcase\b", norm))
    assignment_targets = parse_assignment_map(norm)
    dep_edges = build_dependency_edges(assignment_targets, signals)

    # Optional netlist pass with yosys for richer future usage.
    if use_yosys and paths:
        try:
            with tempfile.TemporaryDirectory() as td:
                out_json = pathlib.Path(td) / "netlist.json"
                script = f"read_verilog {' '.join(str(p) for p in paths)}; proc; opt; write_json {out_json}"
                subprocess.run(["yosys", "-p", script], check=True, capture_output=True, text=True)
                if out_json.exists():
                    # No deep parse yet; existence itself is useful traceability.
                    modules = sorted(set(modules) | {"yosys_netlist_generated"})
        except Exception:
            # Keep flow non-blocking if yosys is unavailable.
            pass

    return RTLInfo(
        raw_text=raw,
        norm_text=norm,
        modules=sorted(set(modules)),
        signals=signals,
        always_blocks=always_blocks,
        case_count=case_count,
        assignment_targets=assignment_targets,
        dependency_edges=dep_edges,
    )


def signal_similarity(a: str, b: str) -> float:
    return difflib.SequenceMatcher(None, a.lower(), b.lower()).ratio()


def best_signal_match(spec_signal: str, rtl_signals: Set[str]) -> Tuple[str, float]:
    s = spec_signal.lower()
    if s in rtl_signals:
        return s, 1.0

    best = ""
    best_score = 0.0
    for r in rtl_signals:
        score = signal_similarity(s, r)
        if score > best_score:
            best, best_score = r, score
    return best, best_score


def cond_to_rtl_fragments(cond: str) -> List[str]:
    c = cond.lower().strip()
    c = c.replace("== 1", "").replace("==1", "")
    c = c.replace("== 0", "==0")
    c = c.replace(" and ", " && ").replace(" or ", " || ")
    c = re.sub(r"\s+", " ", c).strip()
    frags = [c]

    m = re.match(r"([a-z_][a-z0-9_$]*)\s*==\s*0$", c)
    if m:
        sig = m.group(1)
        frags.extend([f"!{sig}", f"~{sig}"])

    m2 = re.match(r"([a-z_][a-z0-9_$]*)$", c)
    if m2:
        sig = m2.group(1)
        frags.extend([sig, f"{sig}==1"])

    return list(dict.fromkeys(frags))


def gen_sva(req: Requirement, clk: str, rst_n: str) -> str:
    cond = req.condition
    if req.kind == "reset_force":
        return (
            f"property p_{req.req_id}; @(posedge {clk}) ({cond}) |-> ({req.signal} == {req.value}); endproperty\n"
            f"assert property(p_{req.req_id});"
        )
    if req.kind == "implication":
        op = "|=>" if req.next_cycle else "|->"
        return (
            f"property p_{req.req_id}; @(posedge {clk}) disable iff (!{rst_n}) ({cond}) {op} ({req.signal} == {req.value}); endproperty\n"
            f"assert property(p_{req.req_id});"
        )
    if req.kind == "never":
        return (
            f"property p_{req.req_id}; @(posedge {clk}) disable iff (!{rst_n}) ({req.condition}) |-> !({req.signal} == {req.value}); endproperty\n"
            f"assert property(p_{req.req_id});"
        )
    if req.kind == "only_when":
        return (
            f"property p_{req.req_id}; @(posedge {clk}) disable iff (!{rst_n}) ({req.signal} == {req.value}) |-> ({req.condition}); endproperty\n"
            f"assert property(p_{req.req_id});"
        )
    return f"// Unable to generate SVA for {req.req_id}"


def compute_confidence(mapping_score: float, cond_hit: bool, assign_hit: bool, kind_bonus: float) -> float:
    # Weighted confidence like: mapping + condition + assignment + semantic bonus.
    score = 0.45 * mapping_score + 0.2 * (1.0 if cond_hit else 0.0) + 0.25 * (1.0 if assign_hit else 0.0) + 0.1 * kind_bonus
    return max(0.0, min(1.0, score))


def status_from_signals(assign_hit: bool, confidence: float, strict_fail: bool = False) -> str:
    if strict_fail and not assign_hit:
        return "FAIL"
    if confidence >= 0.75:
        return "PASS"
    if confidence >= 0.45:
        return "UNKNOWN"
    return "FAIL"


def check_req_against_rtl(req: Requirement, rtl: RTLInfo, clk: str, rst_n: str) -> CheckResult:
    mapped_signal, mapping_score = best_signal_match(req.signal, rtl.signals)
    target = mapped_signal or req.signal.lower()

    val = req.value
    bit_lit = f"1'b{val}"
    cond_frags = cond_to_rtl_fragments(req.condition)

    assign_hit = False
    if target in rtl.assignment_targets:
        for rhs in rtl.assignment_targets[target]:
            if re.search(rf"\b({val}|{bit_lit})\b", rhs):
                assign_hit = True
                break
    if not assign_hit:
        # Fallback direct global search for assignment style.
        patterns = [
            rf"\b{target}\s*<=\s*({val}|{bit_lit})",
            rf"\b{target}\s*=\s*({val}|{bit_lit})",
            rf"\bassign\s+{target}\s*=\s*({val}|{bit_lit})",
        ]
        assign_hit = any(re.search(p, rtl.norm_text) for p in patterns)

    cond_hit = any(frag in rtl.norm_text for frag in cond_frags)

    sva_hint = (
        req.req_id.lower() in rtl.norm_text
        or f"assert property(p_{req.req_id.lower()})" in rtl.norm_text
        or "assert property" in rtl.norm_text
    )

    evidence_bits: List[str] = []
    if mapped_signal and mapped_signal != req.signal.lower():
        evidence_bits.append(f"signal mapped {req.signal}->{mapped_signal} ({mapping_score:.2f})")

    kind_bonus = 0.0

    if req.kind == "never":
        opposite = str(1 - int(val))
        opposite_lit = f"1'b{opposite}"
        guard_pattern = rf"if\s*\(\s*([!~]?\w+|.+?)\s*\)\s*{target}\s*<=\s*({opposite}|{opposite_lit})"
        has_guard = re.search(guard_pattern, rtl.norm_text) is not None
        assign_hit = assign_hit or has_guard or sva_hint
        kind_bonus = 1.0 if has_guard or sva_hint else 0.4
        confidence = compute_confidence(mapping_score, cond_hit, assign_hit, kind_bonus)
        status = status_from_signals(assign_hit, confidence)
        evidence_bits.append("guard/assertion pattern found" if has_guard or sva_hint else "no explicit guard/assertion")
        evidence = "; ".join(evidence_bits) if evidence_bits else "Safety heuristic evaluation"
        return CheckResult(req, status, evidence, gen_sva(req, clk, rst_n), target, mapping_score, confidence)

    if req.kind == "only_when":
        kind_bonus = 0.8
        confidence = compute_confidence(mapping_score, cond_hit, assign_hit, kind_bonus)
        status = status_from_signals(assign_hit, confidence)
        evidence_bits.append("implication inversion check (only-when)")
        evidence = "; ".join(evidence_bits)
        return CheckResult(req, status, evidence, gen_sva(req, clk, rst_n), target, mapping_score, confidence)

    if req.kind == "reset_force":
        kind_bonus = 0.7
        confidence = compute_confidence(mapping_score, cond_hit, assign_hit, kind_bonus)
        status = status_from_signals(assign_hit, confidence, strict_fail=True)
        if cond_hit:
            evidence_bits.append("reset-like condition located")
        evidence_bits.append("forced assignment located" if assign_hit else "forced assignment missing")
        evidence = "; ".join(evidence_bits)
        return CheckResult(req, status, evidence, gen_sva(req, clk, rst_n), target, mapping_score, confidence)

    # implication
    kind_bonus = 0.75 if req.next_cycle else 0.6
    confidence = compute_confidence(mapping_score, cond_hit, assign_hit, kind_bonus)
    status = status_from_signals(assign_hit, confidence, strict_fail=not req.next_cycle)
    if req.next_cycle and status == "PASS":
        # Next-cycle behavior ideally needs formal proof.
        status = "UNKNOWN"
    evidence_bits.append("condition+assignment heuristic evaluated")
    evidence = "; ".join(evidence_bits)
    return CheckResult(req, status, evidence, gen_sva(req, clk, rst_n), target, mapping_score, confidence)


def create_report(results: List[CheckResult], ignored: List[str], rtl: RTLInfo, spec_path: pathlib.Path, rtl_paths: List[pathlib.Path]) -> dict:
    summary = {"PASS": 0, "FAIL": 0, "UNKNOWN": 0}
    for r in results:
        summary[r.status] += 1

    category_counts = Counter(r.req.category for r in results)

    return {
        "inputs": {
            "spec": str(spec_path),
            "rtl": [str(p) for p in rtl_paths],
        },
        "summary": summary,
        "category_summary": dict(category_counts),
        "rtl_structure": {
            "modules": rtl.modules,
            "signal_count": len(rtl.signals),
            "always_blocks": len(rtl.always_blocks),
            "case_count": rtl.case_count,
            "dependency_edge_count": len(rtl.dependency_edges),
        },
        "results": [
            {
                "req_id": r.req.req_id,
                "text": r.req.text,
                "kind": r.req.kind,
                "category": r.req.category,
                "status": r.status,
                "evidence": r.evidence,
                "mapped_signal": r.mapped_signal,
                "mapping_score": round(r.mapping_score, 3),
                "confidence": round(r.confidence, 3),
                "generated_sva": r.generated_sva,
            }
            for r in results
        ],
        "ignored_spec_lines": ignored,
    }


def write_formal_bundle(results: List[CheckResult], out_path: pathlib.Path) -> None:
    lines = ["// Auto-generated SVA bundle", ""]
    for r in results:
        lines.append(r.generated_sva)
        lines.append("")
    out_path.write_text("\n".join(lines))


def run_check(
    spec_path: pathlib.Path,
    rtl_paths: List[pathlib.Path],
    clk: str,
    rst_n: str,
    use_yosys: bool,
) -> dict:
    spec_text = load_spec_text(spec_path)
    requirements, ignored = parse_spec(spec_text)
    if not requirements:
        raise RuntimeError("No parseable requirements found in spec.")

    rtl = parse_rtl(rtl_paths, use_yosys=use_yosys)
    results = [check_req_against_rtl(req, rtl, clk, rst_n) for req in requirements]
    return create_report(results, ignored, rtl, spec_path, rtl_paths)


def run_check_with_formal(
    spec_path: pathlib.Path,
    rtl_paths: List[pathlib.Path],
    clk: str,
    rst_n: str,
    use_yosys: bool,
) -> Tuple[dict, str]:
    spec_text = load_spec_text(spec_path)
    requirements, ignored = parse_spec(spec_text)
    if not requirements:
        raise RuntimeError("No parseable requirements found in spec.")

    rtl = parse_rtl(rtl_paths, use_yosys=use_yosys)
    results = [check_req_against_rtl(req, rtl, clk, rst_n) for req in requirements]
    report = create_report(results, ignored, rtl, spec_path, rtl_paths)
    formal = "\n".join(["// Auto-generated SVA bundle", ""] + [f"{r.generated_sva}\n" for r in results])
    return report, formal


def extract_status_map(report: dict) -> Dict[str, str]:
    m: Dict[str, str] = {}
    for r in report.get("results", []):
        m[r["req_id"]] = r["status"]
    return m


def delta_analysis(old_report: dict, new_report: dict) -> dict:
    old_mods = set(old_report.get("rtl_structure", {}).get("modules", []))
    new_mods = set(new_report.get("rtl_structure", {}).get("modules", []))

    old_status = extract_status_map(old_report)
    new_status = extract_status_map(new_report)

    changed: List[dict] = []
    for req_id in sorted(set(old_status) | set(new_status)):
        o = old_status.get(req_id, "MISSING")
        n = new_status.get(req_id, "MISSING")
        if o != n:
            changed.append({"req_id": req_id, "old": o, "new": n})

    return {
        "module_delta": {
            "added": sorted(new_mods - old_mods),
            "removed": sorted(old_mods - new_mods),
        },
        "requirement_status_delta": changed,
    }


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description="Spec-to-RTL Consistency Checker (NLP + Formal)")
    p.add_argument("--spec", required=True, help="Path to spec text/pdf file")
    p.add_argument("--rtl", required=True, nargs="+", help="RTL/formal source files (current/new)")
    p.add_argument("--rtl-old", nargs="+", help="Optional older RTL files for delta analysis")
    p.add_argument("--clk", default="clk", help="Clock signal for generated SVA")
    p.add_argument("--rst-n", dest="rst_n", default="rst_n", help="Active-low reset signal")
    p.add_argument("--use-yosys", action="store_true", help="Try Yosys netlist extraction if available")
    p.add_argument("--out", default="report.json", help="Output JSON report path")
    p.add_argument("--formal-out", default="assertions.sv", help="Generated SVA output path")
    p.add_argument("--print", action="store_true", dest="do_print", help="Print report JSON")
    return p.parse_args()


def main() -> int:
    args = parse_args()

    spec_path = pathlib.Path(args.spec)
    rtl_paths = [pathlib.Path(x) for x in args.rtl]
    out_path = pathlib.Path(args.out)
    formal_out = pathlib.Path(args.formal_out)

    try:
        current_report, formal_text = run_check_with_formal(
            spec_path, rtl_paths, args.clk, args.rst_n, use_yosys=args.use_yosys
        )
    except Exception as e:
        print(str(e), file=sys.stderr)
        return 2

    formal_out.write_text(formal_text)

    if args.rtl_old:
        old_paths = [pathlib.Path(x) for x in args.rtl_old]
        try:
            old_report = run_check(spec_path, old_paths, args.clk, args.rst_n, use_yosys=args.use_yosys)
            current_report["delta"] = delta_analysis(old_report, current_report)
            current_report["delta"]["baseline_rtl"] = [str(p) for p in old_paths]
        except Exception as e:
            current_report["delta_error"] = str(e)

    out_path.write_text(json.dumps(current_report, indent=2))
    if args.do_print:
        print(json.dumps(current_report, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
