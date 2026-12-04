"""Domain-grounded physical-engineering verification helpers for PLE-Bench.

Targets the top failure modes observed in the 29-task PLE dev baseline (49.1% avg):
1. Silent missing deliverables (e.g., foundation-strategy, solar-witness-test-package).
2. Structural & civil calculation / unit-conversion errors (roof-deck, diaphragm shear, EOR review).
3. 3D IFC4 / MEP routing geometric clashes (data-hall-mep-routing).
"""

from __future__ import annotations

import re

# High-value domain system prompt appended to Phase 1 (Solve)
ENGINEERING_SOLVE_NOTE = (
    "You are a licensed-grade physical engineering agent working inside a Linux "
    "container at {workdir} (no internet access). Follow this strict 4-step workflow:\n"
    "1. RECONNAISSANCE: First list all files in {workdir} and read the entire task "
    "instruction plus every referenced specification, spreadsheet, drawing, or IFC/CAD file. "
    "Extract exact required output file path(s), file format(s), and governing codes "
    "(e.g., ASCE 7, IBC, ACI 318, AISC 360, SDPWS, NEC, NFPA, ASHRAE).\n"
    "2. UNIT & CODE LEDGER: Never do mental math. Write and execute a Python script "
    "for every engineering calculation, explicitly labeling units (SI vs Imperial: "
    "kN/kips, MPa/ksi, psf/kPa, mm/in, ft/m, gpm/L/s) and verifying dimensional consistency.\n"
    "3. GEOMETRY & CLASH CHECKS: For IFC/CAD/MEP routing tasks, programmatically verify "
    "3D bounding-box clearances against structural grids, ducts, and sprinklers via Python "
    "(e.g., ifcopenshell / trimesh / numpy) before exporting the final model.\n"
    "4. DELIVERABLE GATE: Before finishing, run a bash check confirming every required "
    "output file exists at the exact requested path, is non-empty, and (for .xlsx/.docx/.csv) "
    "contains zero formula errors (#REF!, #DIV/0!, #VALUE!, NaN). Reply with a concise "
    "summary listing each delivered file path and key verified numbers."
)

# Focused Phase 2 repair/audit prompt triggered when output files are missing or suspect
ENGINEERING_AUDIT_PROMPT = (
    "INDEPENDENT ENGINEERING AUDIT — DO NOT SKIP:\n"
    "Inspect {workdir} and verify all deliverables required by the original instruction.\n"
    "Specifically check:\n"
    "1. Expected output file(s) exist at the exact path(s) requested and are non-empty: {expected_paths}\n"
    "2. Re-open any generated .xlsx, .docx, .csv, .pdf, or .ifc deliverable via Python to verify "
    "zero formula errors (#REF!, #VALUE!, #NAME?, NaN), consistent SI/Imperial units, and complete "
    "responses to every rubric item.\n"
    "3. If ANY required deliverable is missing, empty, or contains an error, fix and re-verify it now.\n"
    "When verified, return a short final summary of the exact delivered file paths and verified checks."
)

PATH_PATTERN = re.compile(
    r"(?:app/files/output/[A-Za-z0-9_.\-/]+|output/[A-Za-z0-9_.\-/]+|[A-Za-z0-9_.\-/]+\.(?:docx|xlsx|pdf|ifc|csv|json|md|dxf))",
    re.I,
)

# Standard engineering unit conversion constants (exact SI <-> Imperial)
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


def extract_expected_output_paths(instruction: str) -> list[str]:
    """Extracts likely required deliverable file paths mentioned in a task prompt."""
    found: list[str] = []
    for m in PATH_PATTERN.finditer(instruction or ""):
        p = m.group(0).rstrip(".,;:")
        if p not in found:
            found.append(p)
    return found[:12]


def convert_unit(value: float, src_unit: str, dst_unit: str) -> float:
    """Converts common structural/civil engineering units with exact factors."""
    if src_unit == dst_unit:
        return value
    key = (src_unit, dst_unit)
    if key not in UNIT_FACTORS:
        raise ValueError(f"Unsupported unit conversion: {src_unit} -> {dst_unit}")
    return value * UNIT_FACTORS[key]


def build_audit_prompt(workdir: str, instruction: str) -> str:
    """Builds a targeted Phase-2 audit prompt referencing expected deliverable paths."""
    paths = extract_expected_output_paths(instruction)
    paths_str = ", ".join(paths) if paths else "(check original instruction for exact output path)"
    return ENGINEERING_AUDIT_PROMPT.format(workdir=workdir, expected_paths=paths_str)
