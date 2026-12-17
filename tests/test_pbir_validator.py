from __future__ import annotations

import json
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REPORT = ROOT / "NYC Taxi Advanced Analytics.Report"
MODEL = ROOT / "NYC Taxi Analytics.SemanticModel"


def test_real_repo_passes(pbir_validator, tmdl_validator):
    _, summary = tmdl_validator.validate(MODEL)
    schema = tmdl_validator.to_schema_dict(summary)
    findings, stats = pbir_validator.validate(REPORT, schema)
    errors = [f for f in findings if f.level == "ERROR"]
    assert not errors, "\n".join(f.format() for f in errors)
    assert stats.pages == 6
    assert stats.visuals >= 30


def test_duplicate_visual_name(pbir_validator, tmdl_validator, tmp_path):
    _, summary = tmdl_validator.validate(MODEL)
    schema = tmdl_validator.to_schema_dict(summary)
    dst = tmp_path / "Report.Report"
    shutil.copytree(REPORT, dst)
    visuals = sorted(dst.rglob("visual.json"))
    d1 = json.loads(visuals[0].read_text(encoding="utf-8"))
    d2 = json.loads(visuals[1].read_text(encoding="utf-8"))
    d2["name"] = d1["name"]
    visuals[1].write_text(json.dumps(d2, indent=2), encoding="utf-8")
    findings, _ = pbir_validator.validate(dst, schema)
    assert any(f.code == "DUPLICATE_VISUAL_NAME" for f in findings)


def test_unknown_entity_reference(pbir_validator, tmdl_validator, tmp_path):
    _, summary = tmdl_validator.validate(MODEL)
    schema = tmdl_validator.to_schema_dict(summary)
    dst = tmp_path / "Report.Report"
    shutil.copytree(REPORT, dst)
    for vf in sorted(dst.rglob("visual.json")):
        text = vf.read_text(encoding="utf-8")
        if '"_Measures"' in text:
            vf.write_text(text.replace('"_Measures"', '"UnknownEntity"'), encoding="utf-8")
            break
    findings, _ = pbir_validator.validate(dst, schema)
    assert any(f.code == "VISUAL_UNKNOWN_ENTITY" for f in findings)
