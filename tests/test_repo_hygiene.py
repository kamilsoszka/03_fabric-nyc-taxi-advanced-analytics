from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_no_forbidden_files():
    for pat in ("*.pbix", "cache.abf", "localSettings.json"):
        found = list(ROOT.rglob(pat))
        assert not found, f"Zakazane pliki: {found}"


def test_required_root_files():
    for name in ("README.md", "LICENSE", "pyproject.toml", ".gitignore", "SECURITY.md"):
        assert (ROOT / name).exists(), f"Brak {name} w root"


def test_readme_image_links_exist():
    text = (ROOT / "README.md").read_text(encoding="utf-8-sig")
    for m in re.finditer(r"!\[[^\]]*\]\(([^)]+)\)", text):
        img = m.group(1).strip()
        if img.startswith("http"):
            continue
        assert (ROOT / img).exists(), f"Brak obrazu {img}"


def test_hygiene_validator_clean(hygiene):
    findings = hygiene.check_hygiene(ROOT)
    errors = [f for f in findings if f.level == "ERROR"]
    assert not errors, "\n".join(f.format() for f in errors)


def test_fabric_items_have_platform():
    for d in ROOT.iterdir():
        if d.is_dir() and any(
            d.name.endswith(s) for s in (".Report", ".SemanticModel", ".Warehouse", ".DataPipeline", ".Notebook")
        ):
            assert (d / ".platform").exists(), f"Brak .platform w {d.name}"
