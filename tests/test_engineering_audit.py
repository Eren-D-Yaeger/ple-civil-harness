import json, math, subprocess, sys
import pytest
from engineering_audit import (
    CONTAINER_VERIFIER_PY,
    actionable,
    build_manifest,
    build_repair_prompt,
    convert_unit,
    extract_expected_output_paths,
    is_improved,
)


def test_extract_expected_output_paths():
    instr = (
        "Save your final memo to app/files/output/seismic_diaphragm_calc.docx "
        "and supporting workbook at output/diaphragm_loads.xlsx."
    )
    paths = extract_expected_output_paths(instr)
    assert "app/files/output/seismic_diaphragm_calc.docx" in paths
    assert "output/diaphragm_loads.xlsx" in paths


def test_structural_unit_conversions_exact():
    assert math.isclose(convert_unit(10.0, "kip", "kN"), 44.4822, rel_tol=1e-4)
    assert math.isclose(convert_unit(50.0, "ksi", "MPa"), 344.7379, rel_tol=1e-4)
    assert math.isclose(convert_unit(100.0, "psf", "kPa"), 4.7880, rel_tol=1e-4)
    assert math.isclose(convert_unit(12.0, "in", "mm"), 304.8, rel_tol=1e-6)


def test_container_verifier_catches_missing_empty_and_formula_error(tmp_path):
    out_dir = tmp_path / "output"
    out_dir.mkdir()
    (out_dir / "empty.csv").write_text("", encoding="utf-8")
    (out_dir / "bad.csv").write_text("col1,col2\n10,#REF!\n", encoding="utf-8")
    (out_dir / "ok.csv").write_text("col1,col2\n10,20\n", encoding="utf-8")

    manifest = {
        "workdir": str(tmp_path),
        "expected_paths": ["output/missing.docx", "output/empty.csv", "output/bad.csv", "output/ok.csv"],
    }
    r = subprocess.run(
        [sys.executable, "-c", CONTAINER_VERIFIER_PY, json.dumps(manifest)],
        capture_output=True, text=True, check=True,
    )
    data = json.loads(r.stdout.strip())
    checks = [f["check"] for f in data["findings"]]
    assert "deliverable_exists" in checks
    assert "non_empty" in checks
    assert "text_formula_error" in checks
    assert len(actionable(data["findings"], limit=5)) == 3


def test_regression_guard_and_repair_prompt():
    before = [{"severity": "hard", "check": "deliverable_exists", "path": "a.docx", "location": "fs", "observed": "missing", "required": "file"}]
    after_better = []
    after_worse = before + [{"severity": "hard", "check": "xlsx_formula_error", "path": "b.xlsx", "location": "S1!A1", "observed": "#REF!", "required": "num"}]
    assert is_improved(before, after_better) is True
    assert is_improved(before, after_worse) is False
    prompt = build_repair_prompt("/app", before)
    assert "deliverable_exists" in prompt and "a.docx" in prompt
