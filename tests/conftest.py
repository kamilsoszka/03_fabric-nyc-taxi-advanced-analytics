from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


def _load(path: Path, name: str):
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture(scope="session")
def tmdl_validator():
    return _load(ROOT / "src" / "pm_analytics" / "tmdl_validator.py", "pm_tmdl_validator")


@pytest.fixture(scope="session")
def pbir_validator():
    return _load(ROOT / "src" / "pm_analytics" / "pbir_validator.py", "pm_pbir_validator")


@pytest.fixture(scope="session")
def sql_validator():
    return _load(ROOT / "src" / "pm_analytics" / "sql_validator.py", "pm_sql_validator")


@pytest.fixture(scope="session")
def notebook_validator():
    return _load(ROOT / "src" / "pm_analytics" / "notebook_validator.py", "pm_notebook_validator")


@pytest.fixture(scope="session")
def hygiene():
    return _load(ROOT / "src" / "pm_analytics" / "hygiene.py", "pm_hygiene")
