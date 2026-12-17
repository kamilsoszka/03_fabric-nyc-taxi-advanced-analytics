from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
NB = ROOT / "NYC Taxi Report Builder.Notebook" / "notebook-content.py"


def test_real_notebook_passes(notebook_validator):
    findings = notebook_validator.validate(NB)
    errors = [f for f in findings if f.level == "ERROR"]
    assert not errors, "\n".join(f.format() for f in errors)


def test_bad_prologue_detected(notebook_validator, tmp_path):
    dst = tmp_path / "nb.py"
    text = NB.read_text(encoding="utf-8-sig")
    lines = [ln for ln in text.split("\n") if "Fabric notebook source" not in ln]
    dst.write_text("\n".join(lines), encoding="utf-8")
    findings = notebook_validator.validate(dst)
    assert any(f.code == "NOTEBOOK_BAD_PROLOGUE" for f in findings)


def test_getpass_detected(notebook_validator, tmp_path):
    dst = tmp_path / "nb.py"
    dst.write_text("import getpass\n" + NB.read_text(encoding="utf-8-sig"), encoding="utf-8")
    findings = notebook_validator.validate(dst)
    assert any(f.code == "NOTEBOOK_GETPASS_IMPORT" for f in findings)
