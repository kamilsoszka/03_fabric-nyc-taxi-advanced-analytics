#!/usr/bin/env python3
"""Repository hygiene validator for NYC Taxi Advanced Analytics."""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path


@dataclass
class Finding:
    level: str
    code: str
    message: str
    file: str = ""

    def format(self) -> str:
        return f"{self.level:7s} {self.code:24s} [{self.file}] {self.message}"


FORBIDDEN_GLOBS = ("*.pbix", "cache.abf", "localSettings.json")
REQUIRED_ROOT_FILES = ("README.md", "LICENSE", "pyproject.toml", ".gitignore", "SECURITY.md")
FABRIC_ITEM_SUFFIXES = (".Report", ".SemanticModel", ".Warehouse", ".DataPipeline", ".Notebook")


def check_hygiene(repo_root: Path) -> list[Finding]:
    findings: list[Finding] = []
    for pat in FORBIDDEN_GLOBS:
        for p in repo_root.rglob(pat):
            findings.append(Finding("ERROR", "FORBIDDEN_FILE", f"Zakazany plik: {p}", str(p)))
    for name in REQUIRED_ROOT_FILES:
        if not (repo_root / name).exists():
            findings.append(Finding("ERROR", "MISSING_ROOT_FILE", f"Brak {name} w root", str(repo_root / name)))

    readme = repo_root / "README.md"
    if readme.exists():
        text = readme.read_text(encoding="utf-8-sig", errors="replace")
        for m in re.finditer(r"!\[[^\]]*\]\(([^)]+)\)", text):
            img = m.group(1).strip()
            if img.startswith("http"):
                continue
            if not (repo_root / img).exists():
                findings.append(
                    Finding("ERROR", "BROKEN_README_IMAGE", f"README linkuje do nieistniejącego: {img}", str(readme))
                )

    for d in repo_root.iterdir():
        if d.is_dir() and any(d.name.endswith(suf) for suf in FABRIC_ITEM_SUFFIXES):
            if not (d / ".platform").exists():
                findings.append(Finding("WARNING", "MISSING_PLATFORM", f"Brak .platform w {d.name}", str(d)))
    return findings
