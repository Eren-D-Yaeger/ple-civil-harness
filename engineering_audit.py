"""Domain-grounded physical-engineering verification & deterministic audit loop.

Designed with Codex systems-review architecture for PLE-Bench:
1. Pre-done deterministic container verifier injected via `session.exec` (zero extra LLM tokens when clean).
2. Targeted repair only when actionable findings exist (missing/empty/symlinked files, spreadsheet formula errors, empty DOCX/CSV, or missing IFC geometry).
3. Snapshot & rollback (`restore_unless_improved`) so a repair pass can never regress a valid deliverable.
"""

from __future__ import annotations

import base64
import json
import re
import shlex
from typing import Any

ENGINEERING_SOLVE_NOTE = (
    "You are a physical engineering agent inside a Linux container at {workdir} "
    "(no internet access). Follow this strict workflow:\n"
    "1. RECONNAISSANCE: List all files in {workdir} and read the full instruction plus "
    "every referenced specification, spreadsheet, drawing, or CAD/IFC file. Extract exact "
    "output file path(s), format(s), and governing codes (ASCE 7, IBC, ACI 318, AISC 360, SDPWS, NEC, NFPA, ASHRAE).\n"
    "2. PYTHON-ONLY CALCULATIONS & UNITS: Never do mental math. Write and run a Python "
    "script for every calculation with explicit SI/Imperial units (kN/kips, MPa/ksi, psf/kPa, mm/in, ft/m) "
    "and verify all hard safety/feasibility constraints (G=1) before optimizing.\n"
    "3. GEOMETRY & CLASH CHECKS: For IFC/CAD/MEP routing tasks, verify 3D bounding-box "
    "clearances programmatically during route generation (ifcopenshell/numpy) so clashes are resolved before export.\n"
    "4. DELIVERABLE GATE: Confirm every requested output file exists at the exact path, "
    "is non-empty, and has zero formula errors (#REF!, #DIV/0!, #VALUE!, #NAME?, NaN)."
)

PATH_PATTERN = re.compile(
    r"(?:app/files/output/[A-Za-z0-9_.\-/]+|output/[A-Za-z0-9_.\-/]+|[A-Za-z0-9_.\-/]+\.(?:docx|xlsx|pdf|ifc|csv|json|md|dxf))",
    re.I,
)

UNIT_FACTORS = {
    ("kip", "kN"): 4.448221615,
    ("kN", "kip"): 1.0 / 4.448221615,
    ("ksi", "MPa"): 6.894757293,
    ("MPa", "ksi"): 1.0 / 6.894757293,
    ("psf", "kPa"): 0.047880259,
    ("kPa", "psf"): 1.0 / 0.047880259,
    ("ft", "m"): 0.3048,
    ("m", "ft"): 1.0 / 0.3048,
    ("in", "mm"): 25.4,
    ("mm", "in"): 1.0 / 25.4,
}

# Self-contained verifier script executed inside the task container via `session.exec`
CONTAINER_VERIFIER_PY = r'''
import json, os, pathlib, sys

manifest = json.loads(sys.argv[1])
workdir = pathlib.Path(manifest["workdir"]).resolve()
expected = manifest.get("expected_paths", [])
findings = []

FORMULA_ERRS = ("#REF!", "#DIV/0!", "#VALUE!", "#NAME?", "#N/A", "#NUM!")

def add(severity, check, path, location, observed, required):
    findings.append({
        "severity": severity,
        "check": check,
        "path": str(path),
        "location": location,
        "observed": str(observed)[:160],
        "required": str(required)[:160],
    })

def resolve_candidate(p_str):
    p = pathlib.Path(p_str)
    if p.is_absolute():
        return p
    cand = workdir / p
    if cand.exists():
        return cand
    if p_str.startswith("app/") and (pathlib.Path("/") / p_str).exists():
        return pathlib.Path("/") / p_str
    return cand

# 1. Check explicitly expected paths; if none parsed, check output dirs
check_paths = [resolve_candidate(p) for p in expected]
if not check_paths:
    for d in (workdir / "output", workdir / "files" / "output", pathlib.Path("/app/files/output")):
        if d.is_dir():
            check_paths.extend([x for x in d.rglob("*") if x.is_file()])
    if not check_paths:
        add("hard", "deliverable_exists", str(workdir / "output"), "dir", "0 files found", "at least 1 deliverable file")

for path in check_paths:
    if path.is_symlink():
        add("hard", "no_symlink", path, "fs", "symlink", "regular file")
        continue
    if not path.exists():
        add("hard", "deliverable_exists", path, "fs", "missing", "non-empty file at exact path")
        continue
    size = path.stat().st_size
    if size == 0:
        add("hard", "non_empty", path, "fs", "0 bytes", "> 0 bytes")
        continue

    ext = path.suffix.lower()
    if ext == ".xlsx":
        try:
            import openpyxl
            wb = openpyxl.load_workbook(path, data_only=True)
            if not wb.sheetnames:
                add("hard", "xlsx_sheets", path, "workbook", "0 sheets", ">= 1 populated sheet")
            for sname in wb.sheetnames:
                ws = wb[sname]
                for row in ws.iter_rows(values_only=False):
                    for cell in row:
                        v = cell.value
                        if isinstance(v, str) and any(err in v for err in FORMULA_ERRS):
                            add("hard", "xlsx_formula_error", path, f"{sname}!{cell.coordinate}", v, "valid evaluated value")
        except ImportError:
            pass
        except Exception as e:
            add("hard", "xlsx_readable", path, "workbook", f"corrupt: {e}", "valid .xlsx file")
    elif ext == ".docx":
        try:
            import docx
            doc = docx.Document(path)
            total_text = sum(len(p.text.strip()) for p in doc.paragraphs)
            total_tables = len(doc.tables)
            if total_text < 40 and total_tables == 0:
                add("hard", "docx_content", path, "document", f"{total_text} chars, 0 tables", "populated engineering memo")
        except ImportError:
            pass
        except Exception as e:
            add("hard", "docx_readable", path, "document", f"corrupt: {e}", "valid .docx file")
    elif ext in (".csv", ".md", ".txt", ".json"):
        try:
            txt = path.read_text(encoding="utf-8", errors="ignore")
            for err in FORMULA_ERRS:
                if err in txt:
                    add("hard", "text_formula_error", path, "content", err, "no spreadsheet error tokens")
            if ext == ".json":
                json.loads(txt)
        except Exception as e:
            add("hard", "text_parse", path, "content", str(e), "valid UTF-8 / JSON")
    elif ext == ".ifc":
        try:
            import ifcopenshell
            model = ifcopenshell.open(str(path))
            elems = model.by_type("IfcProduct")
            if len(elems) == 0:
                add("hard", "ifc_elements", path, "model", "0 IfcProduct entities", "populated IFC4 geometry")
        except ImportError:
            pass
        except Exception as e:
            add("hard", "ifc_readable", path, "model", f"corrupt: {e}", "valid IFC file")

print(json.dumps({"checked": len(check_paths), "findings": findings}))
'''


def extract_expected_output_paths(instruction: str) -> list[str]:
    found: list[str] = []
    for m in PATH_PATTERN.finditer(instruction or ""):
        p = m.group(0).rstrip(".,;:")
        if p not in found:
            found.append(p)
    return found[:12]


def convert_unit(value: float, src_unit: str, dst_unit: str) -> float:
    if src_unit == dst_unit:
        return value
    key = (src_unit, dst_unit)
    if key not in UNIT_FACTORS:
        raise ValueError(f"Unsupported unit conversion: {src_unit} -> {dst_unit}")
    return value * UNIT_FACTORS[key]


def build_manifest(workdir: str, instruction: str) -> dict[str, Any]:
    return {
        "workdir": workdir,
        "expected_paths": extract_expected_output_paths(instruction),
    }


def actionable(findings: list[dict[str, Any]], limit: int = 5) -> list[dict[str, Any]]:
    """Returns highest-priority hard findings first, capped at `limit`."""
    hard = [f for f in findings if f.get("severity") == "hard"]
    soft = [f for f in findings if f.get("severity") != "hard"]
    return (hard + soft)[:limit]


def is_improved(before: list[dict[str, Any]], after: list[dict[str, Any]]) -> bool:
    """True iff hard failures strictly decreased (or stayed 0 with fewer total findings)."""
    b_hard = sum(1 for f in before if f.get("severity") == "hard")
    a_hard = sum(1 for f in after if f.get("severity") == "hard")
    if a_hard < b_hard:
        return True
    if a_hard == b_hard and len(after) <= len(before):
        return True
    return False


def build_repair_prompt(workdir: str, fixes: list[dict[str, Any]]) -> str:
    lines = [
        f"TARGETED ENGINEERING REPAIR PASS ({workdir}):",
        "The deterministic pre-submission verifier detected the following blocking defects:",
    ]
    for i, f in enumerate(fixes, 1):
        lines.append(
            f"{i}. [{f.get('check')}] {f.get('path')} ({f.get('location')}): "
            f"observed={f.get('observed')} | required={f.get('required')}"
        )
    lines.append(
        "Fix ONLY these concrete defects without breaking existing valid deliverables. "
        "Re-verify in Python/bash and reply with a concise summary of the repaired files."
    )
    return "\n".join(lines)


async def audit_container(
    session: Any, manifest: dict[str, Any], timeout_sec: int = 20
) -> list[dict[str, Any]]:
    """Runs CONTAINER_VERIFIER_PY inside the task container via session.exec."""
    script_b64 = base64.b64encode(CONTAINER_VERIFIER_PY.encode("utf-8")).decode("ascii")
    manifest_arg = shlex.quote(json.dumps(manifest))
    cmd = (
        f"python3 -c \"import base64,sys; exec(base64.b64decode('{script_b64}').decode())\" "
        f"{manifest_arg}"
    )
    try:
        res = await session.exec(cmd, timeout_sec=timeout_sec)
        stdout = (res.get("stdout") if isinstance(res, dict) else getattr(res, "stdout", "")) or ""
        last_line = [ln for ln in stdout.splitlines() if ln.strip().startswith("{")][-1]
        return json.loads(last_line).get("findings", [])
    except Exception as exc:
        await session.log(f"ple-civil-harness: audit_container skipped ({exc})")
        return []


async def snapshot_outputs(session: Any, manifest: dict[str, Any]) -> str:
    """Snapshots existing output files in /tmp before a repair pass."""
    snap_dir = "/tmp/.ple_civil_snap"
    paths = " ".join(shlex.quote(p) for p in manifest.get("expected_paths", []))
    cmd = (
        f"rm -rf {snap_dir} && mkdir -p {snap_dir} && "
        f"for p in {paths}; do [ -f \"$p\" ] && cp --parents \"$p\" {snap_dir}/ 2>/dev/null || true; done"
    )
    try:
        await session.exec(cmd, timeout_sec=15)
    except Exception:
        pass
    return snap_dir


async def restore_snapshot(session: Any, snap_dir: str) -> None:
    """Restores pre-repair deliverables if repair caused a regression."""
    cmd = f"[ -d {snap_dir} ] && cp -a {snap_dir}/. / 2>/dev/null || true"
    try:
        await session.exec(cmd, timeout_sec=15)
        await session.log("ple-civil-harness: rolled back regressive repair to pre-repair snapshot")
    except Exception:
        pass
