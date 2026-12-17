from __future__ import annotations

import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MODEL = ROOT / "NYC Taxi Analytics.SemanticModel"


def test_real_repo_passes(tmdl_validator):
    findings, summary = tmdl_validator.validate(MODEL)
    errors = [f for f in findings if f.level == "ERROR"]
    assert not errors, "\n".join(f.format() for f in errors)
    assert len(summary.tables) == 8
    assert len(summary.measures) == 40
    assert len(summary.relationships) == 8


def test_missing_table_detected(tmdl_validator, tmp_path):
    dst = tmp_path / "Model.SemanticModel"
    shutil.copytree(MODEL, dst)
    (dst / "definition" / "tables" / "Weather.tmdl").unlink()
    findings, _ = tmdl_validator.validate(dst)
    assert any(f.code == "MISSING_TABLE" and "Weather" in f.message for f in findings)


def test_bad_pbism_version(tmdl_validator, tmp_path):
    dst = tmp_path / "Model.SemanticModel"
    shutil.copytree(MODEL, dst)
    (dst / "definition.pbism").write_text('{"$schema": "x", "version": "1.0", "settings": {}}', encoding="utf-8")
    findings, _ = tmdl_validator.validate(dst)
    assert any(f.code == "PBISM_VERSION" for f in findings)


def test_markdown_fence_detected(tmdl_validator, tmp_path):
    dst = tmp_path / "Model.SemanticModel"
    shutil.copytree(MODEL, dst)
    t = dst / "definition" / "tables" / "Weather.tmdl"
    t.write_text(t.read_text(encoding="utf-8") + "\n```\n", encoding="utf-8")
    findings, _ = tmdl_validator.validate(dst)
    assert any(f.code == "TMDL_MARKDOWN_FENCE" for f in findings)


def test_missing_measure_detected(tmdl_validator, tmp_path):
    dst = tmp_path / "Model.SemanticModel"
    shutil.copytree(MODEL, dst)
    m = dst / "definition" / "tables" / "_Measures.tmdl"
    m.write_text(m.read_text(encoding="utf-8").replace("'Total Trips'", "'XXX_Removed'"), encoding="utf-8")
    findings, _ = tmdl_validator.validate(dst)
    assert any(f.code == "MISSING_MEASURE" and "Total Trips" in f.message for f in findings)
