#!/usr/bin/env python3
"""PBIR report validator for NYC Taxi Advanced Analytics."""

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any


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


@dataclass
class ReportStats:
    pages: int = 0
    visuals: int = 0
    field_refs: int = 0


def _read_json(path: Path, findings: list[Finding]) -> Any | None:
    try:
        raw = path.read_text(encoding="utf-8-sig")
    except Exception as exc:
        findings.append(Finding("ERROR", "READ_ERROR", str(exc), str(path)))
        return None
    if "```" in raw:
        findings.append(Finding("ERROR", "JSON_MARKDOWN_FENCE", "Znaleziono ``` w JSON", str(path)))
    try:
        return json.loads(raw)
    except Exception as exc:
        findings.append(Finding("ERROR", "BAD_JSON", f"Niepoprawny JSON: {exc}", str(path)))
        return None


def _extract_entity(expr: Any) -> str | None:
    if not isinstance(expr, dict):
        return None
    sr = expr.get("SourceRef")
    if isinstance(sr, dict) and isinstance(sr.get("Entity"), str):
        return sr["Entity"]
    for v in expr.values():
        if isinstance(v, (dict, list)):
            found = _extract_entity(v)
            if found:
                return found
    return None


def _collect_refs(node: Any, out: list[tuple[str, str]] | None = None) -> list[tuple[str, str]]:
    if out is None:
        out = []
    if isinstance(node, dict):
        for kind in ("Column", "Measure", "HierarchyLevel"):
            val = node.get(kind)
            if isinstance(val, dict) and isinstance(val.get("Property"), str):
                ent = _extract_entity(val.get("Expression"))
                if ent:
                    out.append((ent, val["Property"]))
        for v in node.values():
            if isinstance(v, (dict, list)):
                _collect_refs(v, out)
    elif isinstance(node, list):
        for item in node:
            _collect_refs(item, out)
    return out


def validate(report_dir: Path, model_schema: dict[str, Any]) -> tuple[list[Finding], ReportStats]:
    findings: list[Finding] = []
    stats = ReportStats()

    if not report_dir.exists():
        findings.append(Finding("ERROR", "MISSING_REPORT_DIR", f"Brak {report_dir}", str(report_dir)))
        return findings, stats

    pbir_file = report_dir / "definition.pbir"
    if not pbir_file.exists():
        findings.append(Finding("ERROR", "MISSING_PBIR_DEFINITION", "Brak definition.pbir", str(report_dir)))
    else:
        pdoc = _read_json(pbir_file, findings)
        if isinstance(pdoc, dict):
            dr = pdoc.get("datasetReference", {})
            if not (isinstance(dr, dict) and ("byPath" in dr or "byConnection" in dr)):
                findings.append(
                    Finding(
                        "ERROR",
                        "BAD_DATASET_REFERENCE",
                        "datasetReference musi mieć byPath lub byConnection",
                        str(pbir_file),
                    )
                )

    pages_json = report_dir / "definition" / "pages" / "pages.json"
    if not pages_json.exists():
        findings.append(Finding("ERROR", "MISSING_PAGES_JSON", "Brak pages.json", str(report_dir)))
        return findings, stats

    pdoc = _read_json(pages_json, findings)
    if not isinstance(pdoc, dict):
        return findings, stats
    page_order = pdoc.get("pageOrder", [])
    if not isinstance(page_order, list) or not page_order:
        findings.append(Finding("ERROR", "EMPTY_PAGE_ORDER", "pageOrder puste lub brak", str(pages_json)))
        return findings, stats

    stats.pages = len(page_order)
    for pid in page_order:
        pdir = report_dir / "definition" / "pages" / pid
        pjson = pdir / "page.json"
        if not pjson.exists():
            findings.append(Finding("ERROR", "MISSING_PAGE_JSON", f"Brak page.json dla {pid}", str(pdir)))
            continue
        pd = _read_json(pjson, findings)
        if isinstance(pd, dict) and pd.get("name") != pid:
            findings.append(
                Finding("ERROR", "PAGE_NAME_MISMATCH", f"name={pd.get('name')} != folder {pid}", str(pjson))
            )
        vdir = pdir / "visuals"
        if not vdir.exists() or not any(vdir.iterdir()):
            findings.append(Finding("WARNING", "EMPTY_PAGE", f"Strona {pid} bez wizualizacji", str(pdir)))

    all_visuals = sorted(report_dir.rglob("visual.json"))
    stats.visuals = len(all_visuals)
    names: dict[str, str] = {}
    tables = model_schema.get("tables", {}) if isinstance(model_schema, dict) else {}

    for vf in all_visuals:
        vdoc = _read_json(vf, findings)
        if not isinstance(vdoc, dict):
            continue
        vname = vdoc.get("name")
        if isinstance(vname, str):
            if vname in names:
                findings.append(
                    Finding("ERROR", "DUPLICATE_VISUAL_NAME", f"Duplikat '{vname}': {names[vname]} vs {vf}", str(vf))
                )
            else:
                names[vname] = str(vf)
        refs = _collect_refs(vdoc)
        stats.field_refs += len(refs)
        for ent, prop in refs:
            if ent not in tables:
                findings.append(
                    Finding("ERROR", "VISUAL_UNKNOWN_ENTITY", f"Nieznana tabela '{ent}' w {vf.name}", str(vf))
                )
            else:
                tinfo = tables[ent]
                if prop not in tinfo.get("columns", {}) and prop not in tinfo.get("measures", {}):
                    findings.append(
                        Finding("ERROR", "VISUAL_UNKNOWN_FIELD", f"Brak pola {ent}[{prop}] w {vf.name}", str(vf))
                    )

    rjson = report_dir / "definition" / "report.json"
    if rjson.exists():
        rd = _read_json(rjson, findings)
        if isinstance(rd, dict) and "themeCollection" not in rd:
            findings.append(Finding("WARNING", "NO_THEME", "Brak themeCollection w report.json", str(rjson)))

    return findings, stats


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--report-dir", type=Path, default=Path("NYC Taxi Advanced Analytics.Report"))
    ap.add_argument("--model-schema", type=Path, default=Path("tmp/model_schema.json"))
    args = ap.parse_args(argv)

    if args.model_schema.exists():
        schema = json.loads(args.model_schema.read_text(encoding="utf-8-sig"))
    else:
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        import tmdl_validator  # type: ignore

        _, summary = tmdl_validator.validate()
        schema = tmdl_validator.to_schema_dict(summary)

    findings, stats = validate(args.report_dir, schema)
    errors = [f for f in findings if f.level == "ERROR"]
    warnings = [f for f in findings if f.level == "WARNING"]
    for f in findings:
        print(f.format())
    print(
        f"PBIR_VALIDATOR: pages={stats.pages} visuals={stats.visuals} "
        f"refs={stats.field_refs} errors={len(errors)} warnings={len(warnings)}"
    )
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
