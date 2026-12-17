from __future__ import annotations

import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_real_repo_parity(sql_validator):
    findings = sql_validator.validate(ROOT)
    errors = [f for f in findings if f.level == "ERROR"]
    assert not errors, "\n".join(f.format() for f in errors)


def test_drift_detected(sql_validator, tmp_path):
    dst = tmp_path / "repo"
    shutil.copytree(ROOT / "sql", dst / "sql")
    wh = dst / "WWIAnalyticsWarehouse.Warehouse" / "dbo" / "Views"
    wh.mkdir(parents=True)
    (wh / "vw_TripAnalytics.sql").write_text("CREATE VIEW dbo.vw_TripAnalytics AS SELECT 1 AS X", encoding="utf-8")
    findings = sql_validator.validate(dst)
    assert any(f.code == "SQL_PARITY_DRIFT" for f in findings)
