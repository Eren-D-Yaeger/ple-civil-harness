import math
import pytest
from engineering_audit import (
    build_audit_prompt,
    convert_unit,
    extract_expected_output_paths,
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


def test_build_audit_prompt_includes_paths():
    prompt = build_audit_prompt("/app", "Deliver app/files/output/foundation_memo.docx")
    assert "/app" in prompt
    assert "app/files/output/foundation_memo.docx" in prompt
    assert "#REF!" in prompt
