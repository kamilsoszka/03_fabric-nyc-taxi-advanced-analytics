#!/usr/bin/env python3
"""SQL parity validator between sql/ bootstrap scripts and Warehouse item files."""

from __future__ import annotations

import argparse
import difflib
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

    def format(self) -> str:
        return f"{self.level:7s} {self.code:24s} [{self.file}] {self.message}"


def _normalize_sql(text: str) -> str:
    lines = []
    for line in text.split("\n"):
        if line.strip().startswith("--"):
            continue
        lines.append(line)
    out = "\n".join(lines).upper()
    out = re.sub(r"\bCREATE\s+OR\s+ALTER\b", "CREATE", out)
    out = re.sub(r"^\s*GO\s*$", "", out, flags=re.MULTILINE)
    out = re.sub(r"\s+", " ", out)
    out = re.sub(r";\s*$", "", out)
    return out.strip()


def _extract_procedure(text: str, name: str) -> str | None:
    pat = rf"CREATE\s+(?:OR\s+ALTER\s+)?PROCEDURE\s+{re.escape(name)}\b"
    m = re.search(pat, text, re.IGNORECASE)
    if not m:
        return None
    rest = text[m.end() :]
    go = re.search(r"^\s*GO\s*$", rest, re.MULTILINE)
    if go:
        return text[m.start() : m.end() + go.start()]
    return text[m.start() :]


def validate(repo_root: Path) -> list[Finding]:
    findings: list[Finding] = []
    pairs = [
        (
            repo_root / "sql" / "01_create_vw_TripAnalytics.sql",
            repo_root / "WWIAnalyticsWarehouse.Warehouse" / "dbo" / "Views" / "vw_TripAnalytics.sql",
            "vw_TripAnalytics",
        ),
    ]
    for src, dst, label in pairs:
        if not src.exists():
            findings.append(Finding("WARNING", "SQL_BOOTSTRAP_MISSING", f"Brak {src}", str(src)))
            continue
        if not dst.exists():
            findings.append(Finding("WARNING", "SQL_WAREHOUSE_MISSING", f"Brak {dst}", str(dst)))
            continue
        s_norm = _normalize_sql(src.read_text(encoding="utf-8-sig", errors="replace"))
        d_norm = _normalize_sql(dst.read_text(encoding="utf-8-sig", errors="replace"))
        if s_norm != d_norm:
            diff = list(difflib.unified_diff(s_norm.split(), d_norm.split(), lineterm="", n=1))
            preview = " ".join(diff[:30])
            findings.append(
                Finding(
                    "WARNING",
                    "SQL_PARITY_DRIFT",
                    f"{label}: wykryto dryf między bootstrap a Warehouse. Pierwsze różnice: {preview}",
                    str(src),
                )
            )

    sp_bootstrap = repo_root / "sql" / "03_create_fact_TripAnalytics_and_sp.sql"
    sp_warehouse = (
        repo_root / "WWIAnalyticsWarehouse.Warehouse" / "dbo" / "StoredProcedures" / "usp_BuildTripAnalytics.sql"
    )
    if sp_bootstrap.exists() and sp_warehouse.exists():
        b_text = sp_bootstrap.read_text(encoding="utf-8-sig", errors="replace")
        w_text = sp_warehouse.read_text(encoding="utf-8-sig", errors="replace")
        b_sp = _extract_procedure(b_text, "usp_BuildTripAnalytics")
        if b_sp is None:
            findings.append(
                Finding(
                    "WARNING",
                    "SP_NOT_IN_BOOTSTRAP",
                    "Nie znaleziono usp_BuildTripAnalytics w bootstrap",
                    str(sp_bootstrap),
                )
            )
        else:
            b_norm = _normalize_sql(b_sp)
            w_norm = _normalize_sql(w_text)
            if b_norm != w_norm:
                findings.append(
                    Finding(
                        "WARNING",
                        "SP_PARITY_DRIFT",
                        "usp_BuildTripAnalytics różni się między bootstrap a Warehouse",
                        str(sp_bootstrap),
                    )
                )
    return findings


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--repo-root", type=Path, default=Path("."))
    args = ap.parse_args(argv)
    findings = validate(args.repo_root)
    errors = [f for f in findings if f.level == "ERROR"]
    warnings = [f for f in findings if f.level == "WARNING"]
    for f in findings:
        print(f.format())
    print(f"SQL_VALIDATOR: errors={len(errors)} warnings={len(warnings)}")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
