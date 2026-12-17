#!/usr/bin/env python3
"""Fabric notebook validator for NYC Taxi Report Builder."""

from __future__ import annotations

import argparse
import ast
import re
import sys
from dataclasses import dataclass
from pathlib import Path


@dataclass
class Finding:
    level: str
    code: str
    message: str
    file: str = ""
    line: int | None = None

    def format(self) -> str:
        loc = self.file or ""
        if self.line is not None:
            loc += f":{self.line}"
        prefix = f"[{loc}] " if loc else ""
        return f"{self.level:7s} {self.code:24s} {prefix}{self.message}"


SECRET_PATTERNS = (
    (r'["\']sk-[A-Za-z0-9]{20,}["\']', "OpenAI-style token"),
    (r'["\']eyJ[A-Za-z0-9_-]{20,}\.[A-Za-z0-9_-]{20,}["\']', "JWT token"),
    (r"Bearer\s+[A-Za-z0-9._-]{30,}", "Bearer token"),
)


def validate(nb_path: Path) -> list[Finding]:
    findings: list[Finding] = []
    if not nb_path.exists():
        findings.append(Finding("WARNING", "NOTEBOOK_MISSING", f"Brak {nb_path}", str(nb_path)))
        return findings
    text = nb_path.read_text(encoding="utf-8-sig", errors="replace")
    if "```" in text:
        findings.append(Finding("ERROR", "NOTEBOOK_MARKDOWN_FENCE", "Znaleziono ``` w notebooku", str(nb_path)))
    head = "\n".join(text.split("\n")[:15])
    if "# Fabric notebook source" not in head:
        findings.append(
            Finding(
                "ERROR",
                "NOTEBOOK_BAD_PROLOGUE",
                "Brak '# Fabric notebook source' w pierwszych 15 liniach",
                str(nb_path),
            )
        )
    if "# META {" not in text[:2000]:
        findings.append(Finding("WARNING", "NOTEBOOK_NO_META", "Brak sekcji '# META {'", str(nb_path)))

    try:
        tree = ast.parse(text)
    except SyntaxError as exc:
        findings.append(Finding("ERROR", "NOTEBOOK_SYNTAX_ERROR", f"Błąd składni: {exc.msg}", str(nb_path), exc.lineno))
        return findings

    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name == "getpass":
                    findings.append(
                        Finding(
                            "ERROR",
                            "NOTEBOOK_GETPASS_IMPORT",
                            "import getpass jest zabroniony",
                            str(nb_path),
                            node.lineno,
                        )
                    )
        if isinstance(node, ast.ImportFrom) and node.module == "getpass":
            findings.append(
                Finding("ERROR", "NOTEBOOK_GETPASS_IMPORT", "from getpass jest zabroniony", str(nb_path), node.lineno)
            )
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "input":
            findings.append(
                Finding(
                    "ERROR",
                    "NOTEBOOK_INPUT_CALL",
                    "input() jest zabronione w Fabric notebooku",
                    str(nb_path),
                    node.lineno,
                )
            )

    for pat, label in SECRET_PATTERNS:
        for m in re.finditer(pat, text):
            ln = text[: m.start()].count("\n") + 1
            findings.append(
                Finding("ERROR", "NOTEBOOK_HARDCODED_SECRET", f"Potencjalny sekret ({label})", str(nb_path), ln)
            )

    calls: list[tuple[str, int]] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            fname = ""
            if isinstance(node.func, ast.Attribute):
                fname = node.func.attr
            elif isinstance(node.func, ast.Name):
                fname = node.func.id
            if fname:
                calls.append((fname.lower(), node.lineno))
    updates = [ln for n, ln in calls if "updatedefinition" in n]
    validates = [ln for n, ln in calls if "validat" in n]
    if updates and not validates:
        findings.append(
            Finding(
                "WARNING", "NOTEBOOK_NO_VALIDATION", "updateDefinition bez walidacji przed wywołaniem", str(nb_path)
            )
        )
    elif updates and validates and min(validates) > min(updates):
        findings.append(
            Finding("WARNING", "NOTEBOOK_VALIDATION_ORDER", "Walidacja wywoływana po updateDefinition", str(nb_path))
        )

    return findings


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--notebook", type=Path, default=Path("NYC Taxi Report Builder.Notebook/notebook-content.py"))
    args = ap.parse_args(argv)
    findings = validate(args.notebook)
    errors = [f for f in findings if f.level == "ERROR"]
    warnings = [f for f in findings if f.level == "WARNING"]
    for f in findings:
        print(f.format())
    print(f"NOTEBOOK_VALIDATOR: errors={len(errors)} warnings={len(warnings)}")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
