#!/usr/bin/env python3
"""TMDL validator for NYC Taxi Analytics semantic model."""

from __future__ import annotations

import argparse
import json
import re
import sys
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

REQUIRED_TABLES = (
    "fact_TripAnalytics",
    "Date",
    "Geography",
    "HackneyLicense",
    "Medallion",
    "Time",
    "Weather",
    "_Measures",
)

REQUIRED_RELATIONSHIPS = (
    ("fact_TripAnalytics.DateID", "Date.DateID", True),
    ("fact_TripAnalytics.MedallionID", "Medallion.MedallionID", True),
    ("fact_TripAnalytics.HackneyLicenseID", "HackneyLicense.HackneyLicenseID", True),
    ("fact_TripAnalytics.PickupTimeID", "Time.TimeID", True),
    ("fact_TripAnalytics.PickupGeographyID", "Geography.GeographyID", True),
    ("Weather.DateID", "Date.DateID", True),
    ("fact_TripAnalytics.DropoffTimeID", "Time.TimeID", False),
    ("fact_TripAnalytics.DropoffGeographyID", "Geography.GeographyID", False),
)

REQUIRED_MEASURES = (
    "Total Trips",
    "Recorded Revenue",
    "Calculated Revenue",
    "Fare Revenue",
    "Tip Revenue",
    "Average Trip Amount",
    "Total Distance Miles",
    "Average Distance Miles",
    "Average Duration Minutes",
    "Average Speed MPH",
    "Revenue per Mile",
    "Total Passengers",
    "Average Passengers per Trip",
    "Tip Rate",
    "Surcharge Revenue",
    "Tax Revenue",
    "Tolls Revenue",
    "Reconciliation Difference",
    "Reconciled Trips",
    "Exception Trips",
    "Reconciliation Rate",
    "Exception Rate",
    "Trips MTD",
    "Trips YTD",
    "Revenue MTD",
    "Revenue YTD",
    "Revenue Previous Month",
    "Revenue MoM Change",
    "Revenue MoM Change %",
    "Revenue Previous Year",
    "Revenue YoY Change %",
    "Average Temperature (F)",
    "Average Precipitation (in)",
    "Rainy Day Trips",
    "Dry Day Trips",
    "Trips by Dropoff Geography",
    "Revenue by Dropoff Geography",
    "Trips by Dropoff Time",
    "Payment Type Rank by Revenue",
    "Pickup County Rank by Revenue",
)

DIRECTLAKE_EXPRESSION_NAME = "DatabaseQuery"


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
class ModelSummary:
    model_dir: Path | None = None
    tables: dict[str, dict[str, Any]] = field(default_factory=dict)
    relationships: list[dict[str, Any]] = field(default_factory=list)
    measures: dict[str, dict[str, Any]] = field(default_factory=dict)
    pbism_version: str | None = None
    expression_name: str | None = None


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8-sig", errors="replace").replace("\r\n", "\n").replace("\r", "\n")


def _indent(line: str) -> int:
    return len(line) - len(line.lstrip("\t"))


def _parse_pbism(model_dir: Path, findings: list[Finding]) -> str | None:
    pbism = model_dir / "definition.pbism"
    if not pbism.exists():
        findings.append(Finding("ERROR", "MISSING_PBISM", "Brak definition.pbism", str(model_dir)))
        return None
    try:
        data = json.loads(_read(pbism))
    except Exception as exc:
        findings.append(Finding("ERROR", "BAD_PBISM_JSON", f"Niepoprawny JSON: {exc}", str(pbism)))
        return None
    version = str(data.get("version", "0"))
    try:
        if float(version) < 4.0:
            findings.append(Finding("ERROR", "PBISM_VERSION", f"wersja {version}, wymagane >= 4.0", str(pbism)))
    except ValueError:
        findings.append(Finding("ERROR", "PBISM_VERSION", f"niepoprawna wersja: {version}", str(pbism)))
    return version


def _parse_tables(model_dir: Path, findings: list[Finding]) -> dict[str, dict[str, Any]]:
    tables: dict[str, dict[str, Any]] = {}
    tdir = model_dir / "definition" / "tables"
    if not tdir.exists():
        findings.append(Finding("ERROR", "NO_TABLES_DIR", f"Brak {tdir}", str(model_dir)))
        return tables
    for tmdl in sorted(tdir.glob("*.tmdl")):
        text = _read(tmdl)
        if "```" in text:
            findings.append(Finding("ERROR", "TMDL_MARKDOWN_FENCE", "Znaleziono ``` w TMDL", str(tmdl)))
        lines = text.split("\n")
        table_name = None
        columns: set[str] = set()
        measures: set[str] = set()
        partitions: list[dict[str, str]] = []
        data_category_time = False
        i = 0
        while i < len(lines):
            line = lines[i]
            st = line.strip()
            if table_name is None:
                m = re.match(r"^table\s+(\S+)", st)
                if m:
                    table_name = m.group(1).strip("'\"")
                    i += 1
                    continue
            if st.startswith("dataCategory: Time"):
                data_category_time = True
            m = re.match(r"^column\s+(\S+)", st)
            if m and _indent(line) == 1:
                columns.add(m.group(1).strip("'\""))
            m = re.match(r"^measure\s+(?:'([^']+)'|\"([^\"]+)\"|([^=]+?))\s*=", st)
            if m and _indent(line) == 1:
                mname = (m.group(1) or m.group(2) or m.group(3)).strip()
                measures.add(mname)
            if st.startswith("partition ") and _indent(line) == 1:
                pname = st.split()[1].split("=")[0].strip()
                part = {"name": pname, "mode": None, "entityName": None, "schemaName": None, "expressionSource": None}
                base = _indent(line)
                i += 1
                while i < len(lines):
                    nl = lines[i]
                    if not nl.strip():
                        i += 1
                        continue
                    if _indent(nl) <= base:
                        break
                    pl = nl.strip()
                    if pl.startswith("mode:"):
                        part["mode"] = pl.split(":", 1)[1].strip()
                    elif pl.startswith("entityName:"):
                        part["entityName"] = pl.split(":", 1)[1].strip()
                    elif pl.startswith("schemaName:"):
                        part["schemaName"] = pl.split(":", 1)[1].strip()
                    elif pl.startswith("expressionSource:"):
                        part["expressionSource"] = pl.split(":", 1)[1].strip().strip("'\"")
                    i += 1
                partitions.append(part)
                continue
            i += 1
        if table_name:
            tables[table_name] = {
                "file": str(tmdl),
                "columns": columns,
                "measures": measures,
                "partitions": partitions,
                "dataCategory_Time": data_category_time,
            }
    return tables


def _parse_relationships(model_dir: Path, findings: list[Finding]) -> list[dict[str, Any]]:
    rfile = model_dir / "definition" / "relationships.tmdl"
    if not rfile.exists():
        findings.append(Finding("ERROR", "NO_RELATIONSHIPS_FILE", f"Brak {rfile}", str(model_dir)))
        return []
    rels: list[dict[str, Any]] = []
    cur: dict[str, Any] | None = None
    for line in _read(rfile).split("\n"):
        st = line.strip()
        if st.startswith("relationship "):
            if cur:
                rels.append(cur)
            cur = {"name": st.split()[1], "from": None, "to": None, "active": True}
        elif cur is not None:
            if st.startswith("fromColumn:"):
                cur["from"] = st.split(":", 1)[1].strip()
            elif st.startswith("toColumn:"):
                cur["to"] = st.split(":", 1)[1].strip()
            elif st.startswith("isActive:"):
                cur["active"] = st.split(":", 1)[1].strip().lower() == "true"
    if cur:
        rels.append(cur)
    return rels


def _parse_expressions(model_dir: Path, findings: list[Finding]) -> str | None:
    efile = model_dir / "definition" / "expressions.tmdl"
    if not efile.exists():
        findings.append(Finding("ERROR", "NO_EXPRESSIONS_FILE", f"Brak {efile}", str(model_dir)))
        return None
    for line in _read(efile).split("\n"):
        st = line.strip()
        m = re.match(r"^expression\s+(\S+)\s*=", st)
        if m:
            return m.group(1).strip("'\"")
    findings.append(Finding("ERROR", "NO_EXPRESSION_DEFINED", "Brak expression w expressions.tmdl", str(efile)))
    return None


def validate(model_dir: Path | None = None) -> tuple[list[Finding], ModelSummary]:
    if model_dir is None:
        model_dir = Path("NYC Taxi Analytics.SemanticModel")
    findings: list[Finding] = []
    summary = ModelSummary(model_dir=model_dir)

    if not model_dir.exists():
        findings.append(Finding("ERROR", "MISSING_MODEL_DIR", f"Brak {model_dir}", str(model_dir)))
        return findings, summary

    summary.pbism_version = _parse_pbism(model_dir, findings)
    summary.tables = _parse_tables(model_dir, findings)
    summary.relationships = _parse_relationships(model_dir, findings)
    summary.expression_name = _parse_expressions(model_dir, findings)

    if summary.expression_name and summary.expression_name != DIRECTLAKE_EXPRESSION_NAME:
        findings.append(
            Finding(
                "WARNING",
                "EXPRESSION_NAME",
                f"expression={summary.expression_name} (oczekiwano {DIRECTLAKE_EXPRESSION_NAME})",
                str(model_dir),
            )
        )

    for tname in REQUIRED_TABLES:
        if tname not in summary.tables:
            findings.append(Finding("ERROR", "MISSING_TABLE", f"Brak tabeli {tname}", str(model_dir)))

    for tname, tinfo in summary.tables.items():
        if not tinfo["partitions"]:
            findings.append(
                Finding("ERROR", "MISSING_PARTITION", f"Tabela {tname} nie ma żadnej partycji", tinfo["file"])
            )
        elif tname != "_Measures":
            for p in tinfo["partitions"]:
                if p["mode"] != "directLake":
                    findings.append(
                        Finding(
                            "ERROR",
                            "PARTITION_NOT_DIRECTLAKE",
                            f"{tname}.{p['name']}: mode={p['mode']}, oczekiwano directLake",
                            tinfo["file"],
                        )
                    )
                if p["mode"] == "directLake" and p["expressionSource"] != DIRECTLAKE_EXPRESSION_NAME:
                    findings.append(
                        Finding(
                            "ERROR",
                            "PARTITION_BAD_EXPRESSION",
                            f"{tname}.{p['name']}: expressionSource={p['expressionSource']}",
                            tinfo["file"],
                        )
                    )
        if tname == "Date" and not tinfo["dataCategory_Time"]:
            findings.append(
                Finding("WARNING", "DATE_NO_TIME_CATEGORY", "Tabela Date nie ma dataCategory: Time", tinfo["file"])
            )

    if "_Measures" in summary.tables:
        mset = summary.tables["_Measures"]["measures"]
        for m in REQUIRED_MEASURES:
            if m not in mset:
                findings.append(
                    Finding(
                        "ERROR", "MISSING_MEASURE", f"Brak miary _Measures['{m}']", summary.tables["_Measures"]["file"]
                    )
                )
            else:
                summary.measures[m] = {"table": "_Measures"}
        if len(mset) != len(REQUIRED_MEASURES):
            findings.append(
                Finding(
                    "WARNING",
                    "MEASURE_COUNT",
                    f"Liczba miar: {len(mset)} (oczekiwano {len(REQUIRED_MEASURES)})",
                    summary.tables["_Measures"]["file"],
                )
            )

    actual = {(r["from"], r["to"], r["active"]) for r in summary.relationships}
    for pair in REQUIRED_RELATIONSHIPS:
        if pair not in actual:
            findings.append(
                Finding(
                    "ERROR",
                    "MISSING_RELATIONSHIP",
                    f"Brak relacji {pair[0]} -> {pair[1]} (active={pair[2]})",
                    str(model_dir),
                )
            )
    for r in summary.relationships:
        if r["active"] and r["from"] and r["to"]:
            if r["from"].split(".")[0] not in summary.tables or r["to"].split(".")[0] not in summary.tables:
                findings.append(
                    Finding(
                        "ERROR",
                        "RELATIONSHIP_UNKNOWN_TABLE",
                        f"Relacja {r['name']} wskazuje nieznaną tabelę",
                        str(model_dir),
                    )
                )

    return findings, summary


def to_schema_dict(summary: ModelSummary) -> dict[str, Any]:
    tables_dict: dict[str, Any] = {}
    for tname, tinfo in summary.tables.items():
        tables_dict[tname] = {
            "columns": {c: {"dataType": None} for c in sorted(tinfo["columns"])},
            "measures": {m: {"formatString": None} for m in sorted(tinfo["measures"])},
        }
    return {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "pbism_version": summary.pbism_version,
        "expression_name": summary.expression_name,
        "tables": tables_dict,
        "relationships": summary.relationships,
    }


def export_schema(summary: ModelSummary, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(to_schema_dict(summary), indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--model-dir", type=Path, default=None)
    ap.add_argument("--export-schema", type=Path, default=None)
    args = ap.parse_args(argv)
    findings, summary = validate(args.model_dir)
    errors = [f for f in findings if f.level == "ERROR"]
    warnings = [f for f in findings if f.level == "WARNING"]
    for f in findings:
        print(f.format())
    if args.export_schema:
        export_schema(summary, args.export_schema)
        print(f"Exported schema: {args.export_schema}")
    print(
        f"TMDL_VALIDATOR: tables={len(summary.tables)} measures={len(summary.measures)} "
        f"relationships={len(summary.relationships)} errors={len(errors)} warnings={len(warnings)}"
    )
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
