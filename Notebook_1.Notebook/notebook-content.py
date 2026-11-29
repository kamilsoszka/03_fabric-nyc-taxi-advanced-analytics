# Fabric notebook source

# METADATA ********************

# META {
# META   "kernel_info": {
# META     "name": "synapse_pyspark"
# META   },
# META   "dependencies": {}
# META }

# CELL ********************

# WORKSPACE_BLUEPRINT_AUDIT_MARKER
# ==============================================================================
# Microsoft Fabric Workspace Inspector / Audit Exporter
# Cel: Zebranie kompletnych metadanych, schematów, kodu ETL, TMDL, pipeline'ów
#      oraz definicji raportów do oceny technicznej i architektonicznej.
# ==============================================================================

import base64
import json
import os
import re
import traceback
from datetime import datetime, timezone
from pathlib import Path

import sempy.fabric as fabric
from IPython.display import HTML, display

# ------------------------------------------------------------------------------
# 1. KONFIGURACJA
# ------------------------------------------------------------------------------
TARGET_WORKSPACE = None          # None = bieżący workspace; lub podaj nazwę / GUID
INSPECT_DELTA_ROW_COUNTS = True  # Czy odczytać liczbę wierszy i kolumny tabel Delta przez Sparka
INCLUDE_FULL_NOTEBOOK_CODE = True
INCLUDE_TMDL_DEFINITIONS = True
INCLUDE_PIPELINE_DETAILS = True
INCLUDE_REPORT_DETAILS = True
SAVE_TO_ATTACHED_LAKEHOUSE = True

# ------------------------------------------------------------------------------
# 2. FUNKCJE POMOCNICZE API & DEKODOWANIA
# ------------------------------------------------------------------------------
client = fabric.FabricRestClient()

try:
    pbi_client = fabric.PowerBIRestClient()
except Exception:
    pbi_client = None


def resolve_target_workspace(target):
    if target is None:
        ws_id = fabric.get_workspace_id()
    else:
        try:
            ws_id = fabric.resolve_workspace_id(target)
        except Exception:
            ws_id = str(target)
    try:
        ws_name = fabric.resolve_workspace_name(ws_id)
    except Exception:
        ws_name = str(ws_id)
    return ws_id, ws_name


def get_paged(rest_client, path, data_key="value"):
    results = []
    next_url = path
    while next_url:
        resp = rest_client.get(next_url)
        resp.raise_for_status()
        payload = resp.json()
        items = payload.get(data_key) or payload.get("data") or []
        results.extend(items)
        next_url = payload.get("continuationUri")
        if not next_url and payload.get("continuationToken"):
            sep = "&" if "?" in path else "?"
            next_url = f"{path}{sep}continuationToken={payload['continuationToken']}"
    return results


def safe_get(rest_client, path):
    try:
        resp = rest_client.get(path)
        if resp.status_code >= 400:
            return None, f"HTTP {resp.status_code}: {resp.text[:300]}"
        return resp.json(), None
    except Exception as ex:
        return None, str(ex)


def get_definition_parts(rest_client, ws_id, item_id, fmt=None):
    suffix = f"?format={fmt}" if fmt else ""
    endpoint = f"v1/workspaces/{ws_id}/items/{item_id}/getDefinition{suffix}"
    try:
        resp = rest_client.post(endpoint, lro_wait=True)
        if resp.status_code >= 400:
            return None, f"HTTP {resp.status_code}: {resp.text[:300]}"
        data = resp.json()
        parts = data.get("definition", {}).get("parts", [])
        decoded = {}
        for part in parts:
            path = part.get("path", "")
            payload_b64 = part.get("payload", "")
            if part.get("payloadType") == "InlineBase64" and payload_b64:
                try:
                    decoded[path] = base64.b64decode(payload_b64).decode("utf-8", errors="replace")
                except Exception:
                    decoded[path] = "<binary/decode_error>"
            else:
                decoded[path] = payload_b64
        return decoded, None
    except Exception as ex:
        return None, str(ex)


def df_to_records(df):
    if df is None or df.empty:
        return []
    return json.loads(df.to_json(orient="records", date_format="iso"))


def parse_notebook_content(parts):
    if not parts:
        return {"format": "unknown", "is_self_inspector": False, "cells": [], "metadata": {}}

    for path, content in parts.items():
        if "WORKSPACE_BLUEPRINT_AUDIT_MARKER" in content:
            return {"format": path, "is_self_inspector": True, "cells": [], "metadata": {}}

    # Obsługa notebook-content.ipynb
    for path, content in parts.items():
        if path.endswith(".ipynb"):
            try:
                nb = json.loads(content)
                cells_out = []
                for idx, cell in enumerate(nb.get("cells", []), start=1):
                    src = cell.get("source", [])
                    src_text = "".join(src) if isinstance(src, list) else str(src)
                    cells_out.append({
                        "index": idx,
                        "cell_type": cell.get("cell_type"),
                        "source": src_text,
                    })
                return {
                    "format": path,
                    "is_self_inspector": False,
                    "metadata": nb.get("metadata", {}),
                    "cells": cells_out,
                }
            except Exception as ex:
                return {"format": path, "is_self_inspector": False, "error": str(ex), "raw": content}

    # Obsługa notebook-content.py (fabricGitSource)
    for path, content in parts.items():
        if path.startswith("notebook-content"):
            return {
                "format": path,
                "is_self_inspector": False,
                "metadata": {},
                "raw_script": content,
            }

    return {"format": "other", "is_self_inspector": False, "parts_keys": list(parts.keys())}


def summarize_report_parts(parts):
    if not parts:
        return {}

    summary = {"format": "unknown", "parts": sorted(parts.keys())}

    # 1. Powiązanie z modelem semantycznym (definition.pbir)
    if "definition.pbir" in parts:
        try:
            summary["pbir_connection"] = json.loads(parts["definition.pbir"])
        except Exception:
            summary["pbir_connection"] = parts["definition.pbir"]

    # 2. Sprawdzenie czy to PBIR (definition/pages/...) czy klasyczny report.json
    page_files = [p for p in parts if re.match(r"definition/pages/.+/page\.json$", p)]
    if page_files:
        summary["format"] = "PBIR"
        pages = []
        for pf in sorted(page_files):
            try:
                pdata = json.loads(parts[pf])
                page_dir = pf.rsplit("/", 1)[0]
                visual_files = [v for v in parts if v.startswith(f"{page_dir}/visuals/") and v.endswith("/visual.json")]
                visuals = []
                for vf in sorted(visual_files):
                    try:
                        vdata = json.loads(parts[vf])
                        v_obj = vdata.get("visual", {})
                        visuals.append({
                            "name": vdata.get("name"),
                            "visualType": v_obj.get("visualType"),
                            "position": vdata.get("position"),
                            "title": (
                                v_obj.get("visualContainerObjects", {})
                                .get("title", [{}])[0]
                                .get("properties", {})
                                .get("text")
                            ),
                        })
                    except Exception:
                        visuals.append({"file": vf, "parse_error": True})
                pages.append({
                    "name": pdata.get("name"),
                    "displayName": pdata.get("displayName"),
                    "width": pdata.get("width"),
                    "height": pdata.get("height"),
                    "visual_count": len(visuals),
                    "visuals": visuals,
                })
            except Exception as ex:
                pages.append({"file": pf, "error": str(ex)})
        summary["pages"] = pages
        if "definition/report.json" in parts:
            try:
                rj = json.loads(parts["definition/report.json"])
                summary["themeCollection"] = rj.get("themeCollection")
                summary["settings"] = rj.get("settings")
            except Exception:
                pass
    elif "report.json" in parts:
        summary["format"] = "PBIR-Legacy (report.json)"
        try:
            rj = json.loads(parts["report.json"])
            pages = []
            for sec in rj.get("sections", []):
                visuals = []
                for vc in sec.get("visualContainers", []):
                    try:
                        cfg = json.loads(vc.get("config", "{}"))
                        sv = cfg.get("singleVisual", {})
                        visuals.append({
                            "visualType": sv.get("visualType"),
                            "projections": sv.get("projections"),
                        })
                    except Exception:
                        visuals.append({"parse_error": True})
                pages.append({
                    "name": sec.get("name"),
                    "displayName": sec.get("displayName"),
                    "width": sec.get("width"),
                    "height": sec.get("height"),
                    "visual_count": len(visuals),
                    "visuals": visuals,
                })
            summary["pages"] = pages
        except Exception as ex:
            summary["report_json_error"] = str(ex)

    return summary


# ------------------------------------------------------------------------------
# 3. ZBIERANIE DANYCH Z WORKSPACE'U
# ------------------------------------------------------------------------------
ws_id, ws_name = resolve_target_workspace(TARGET_WORKSPACE)
print(f"Rozpoczynam audyt workspace'u: {ws_name} ({ws_id})")

audit = {
    "generated_at_utc": datetime.now(timezone.utc).isoformat(),
    "workspace": {"id": ws_id, "name": ws_name},
    "workspace_details": None,
    "git_connection": None,
    "git_status": None,
    "items": [],
    "lakehouses": [],
    "warehouses": [],
    "notebooks": [],
    "pipelines": [],
    "semantic_models": [],
    "reports": [],
    "other_items_definitions": [],
}

# Szczegóły workspace'u
ws_details, ws_err = safe_get(client, f"v1/workspaces/{ws_id}")
audit["workspace_details"] = ws_details if ws_details else {"error": ws_err}

# Git connection & status
git_conn, git_conn_err = safe_get(client, f"v1/workspaces/{ws_id}/git/connection")
audit["git_connection"] = git_conn if git_conn else {"info": git_conn_err}

git_stat, git_stat_err = safe_get(client, f"v1/workspaces/{ws_id}/git/status")
audit["git_status"] = git_stat if git_stat else {"info": git_stat_err}

# Lista wszystkich artefaktów
items = get_paged(client, f"v1/workspaces/{ws_id}/items")
audit["items"] = items
print(f"Znaleziono {len(items)} artefaktów w workspace.")

spark_session = globals().get("spark")

# --- LAKEHOUSES ---
for item in [i for i in items if i.get("type") == "Lakehouse"]:
    lh_id = item["id"]
    lh_name = item["displayName"]
    print(f"  [Lakehouse] {lh_name}")

    lh_meta, lh_meta_err = safe_get(client, f"v1/workspaces/{ws_id}/lakehouses/{lh_id}")

    try:
        tables = get_paged(client, f"v1/workspaces/{ws_id}/lakehouses/{lh_id}/tables", data_key="data")
    except Exception as ex:
        tables = [{"error": str(ex)}]

    try:
        shortcuts = get_paged(client, f"v1/workspaces/{ws_id}/items/{lh_id}/shortcuts", data_key="value")
    except Exception as ex:
        shortcuts = [{"error": str(ex)}]

    # Opcjonalna inspekcja schematu i liczby wierszy tabel Delta przez Sparka
    if INSPECT_DELTA_ROW_COUNTS and spark_session is not None:
        for tbl in tables:
            if isinstance(tbl, dict) and tbl.get("format") == "Delta" and tbl.get("location"):
                try:
                    df_tbl = spark_session.read.format("delta").load(tbl["location"])
                    tbl["row_count"] = df_tbl.count()
                    tbl["schema_columns"] = [{"name": f.name, "type": f.dataType.simpleString()} for f in df_tbl.schema.fields]
                except Exception as ex:
                    tbl["spark_inspection_error"] = str(ex)[:250]

    audit["lakehouses"].append({
        "id": lh_id,
        "name": lh_name,
        "description": item.get("description"),
        "metadata": lh_meta if lh_meta else {"error": lh_meta_err},
        "tables": tables,
        "shortcuts": shortcuts,
    })

# --- WAREHOUSES ---
for item in [i for i in items if i.get("type") == "Warehouse"]:
    wh_id = item["id"]
    wh_name = item["displayName"]
    print(f"  [Warehouse] {wh_name}")
    wh_meta, wh_err = safe_get(client, f"v1/workspaces/{ws_id}/warehouses/{wh_id}")
    audit["warehouses"].append({
        "id": wh_id,
        "name": wh_name,
        "metadata": wh_meta if wh_meta else {"error": wh_err},
    })

# --- NOTEBOOKS ---
for item in [i for i in items if i.get("type") == "Notebook"]:
    nb_id = item["id"]
    nb_name = item["displayName"]
    parts, err = get_definition_parts(client, ws_id, nb_id)
    if err:
        print(f"  [Notebook] {nb_name} -> błąd: {err}")
        audit["notebooks"].append({"id": nb_id, "name": nb_name, "error": err})
        continue

    parsed = parse_notebook_content(parts)
    if parsed.get("is_self_inspector"):
        print(f"  [Notebook] {nb_name} -> pomijam bieżący skrypt audytowy")
        continue

    print(f"  [Notebook] {nb_name} ({parsed.get('format')})")
    audit["notebooks"].append({
        "id": nb_id,
        "name": nb_name,
        "description": item.get("description"),
        "parsed": parsed,
    })

# --- DATA PIPELINES ---
for item in [i for i in items if i.get("type") == "DataPipeline"]:
    pl_id = item["id"]
    pl_name = item["displayName"]
    print(f"  [DataPipeline] {pl_name}")
    parts, err = get_definition_parts(client, ws_id, pl_id)
    if err:
        audit["pipelines"].append({"id": pl_id, "name": pl_name, "error": err})
    else:
        parsed_pl = {}
        if "pipeline-content.json" in parts:
            try:
                parsed_pl = json.loads(parts["pipeline-content.json"])
            except Exception:
                parsed_pl = {"raw": parts["pipeline-content.json"]}
        audit["pipelines"].append({
            "id": pl_id,
            "name": pl_name,
            "description": item.get("description"),
            "definition": parsed_pl,
        })

# --- SEMANTIC MODELS ---
for item in [i for i in items if i.get("type") == "SemanticModel"]:
    sm_id = item["id"]
    sm_name = item["displayName"]
    print(f"  [SemanticModel] {sm_name}")

    sm_entry = {
        "id": sm_id,
        "name": sm_name,
        "description": item.get("description"),
        "tmdl_parts": None,
        "tmdl_error": None,
        "sempy_tables": None,
        "sempy_columns": None,
        "sempy_measures": None,
        "sempy_relationships": None,
        "sempy_expressions": None,
        "refresh_history": None,
    }

    if INCLUDE_TMDL_DEFINITIONS:
        parts, err = get_definition_parts(client, ws_id, sm_id, fmt="TMDL")
        if err:
            sm_entry["tmdl_error"] = err
        else:
            sm_entry["tmdl_parts"] = parts

    # Uzupełnienie / weryfikacja przez sempy.fabric (TOM)
    for key, fn in [
        ("sempy_tables", lambda: fabric.list_tables(dataset=sm_id, workspace=ws_id, extended=True)),
        ("sempy_columns", lambda: fabric.list_columns(dataset=sm_id, workspace=ws_id, extended=True)),
        ("sempy_measures", lambda: fabric.list_measures(dataset=sm_id, workspace=ws_id)),
        ("sempy_relationships", lambda: fabric.list_relationships(dataset=sm_id, workspace=ws_id)),
        ("sempy_expressions", lambda: fabric.list_expressions(dataset=sm_id, workspace=ws_id)),
    ]:
        try:
            sm_entry[key] = df_to_records(fn())
        except Exception as ex:
            sm_entry[key] = {"error": str(ex)[:250]}

    # Historia odświeżeń (Power BI REST API)
    if pbi_client is not None:
        ref_data, ref_err = safe_get(pbi_client, f"/v1.0/myorg/groups/{ws_id}/datasets/{sm_id}/refreshes?$top=5")
        sm_entry["refresh_history"] = ref_data.get("value") if ref_data else {"info": ref_err}

    audit["semantic_models"].append(sm_entry)

# --- REPORTS ---
for item in [i for i in items if i.get("type") == "Report"]:
    rp_id = item["id"]
    rp_name = item["displayName"]
    print(f"  [Report] {rp_name}")
    if INCLUDE_REPORT_DETAILS:
        parts, err = get_definition_parts(client, ws_id, rp_id)
        if err:
            audit["reports"].append({"id": rp_id, "name": rp_name, "error": err})
        else:
            audit["reports"].append({
                "id": rp_id,
                "name": rp_name,
                "description": item.get("description"),
                "summary": summarize_report_parts(parts),
            })

# --- POZOSTAŁE ARTEFAKTY (np. Dataflow, SparkJobDefinition, CopyJob) ---
handled_types = {"Lakehouse", "Warehouse", "Notebook", "DataPipeline", "SemanticModel", "Report", "SQLEndpoint"}
for item in [i for i in items if i.get("type") not in handled_types]:
    parts, err = get_definition_parts(client, ws_id, item["id"])
    audit["other_items_definitions"].append({
        "id": item["id"],
        "name": item["displayName"],
        "type": item.get("type"),
        "parts_keys": list(parts.keys()) if parts else None,
        "parts": parts if (parts and len(json.dumps(parts)) < 50000) else None,
        "error": err,
    })

# ------------------------------------------------------------------------------
# 4. GENEROWANIE CZYTELNEGO RAPORTU MARKDOWN
# ------------------------------------------------------------------------------
md = []
md.append(f"# Fabric Workspace Audit: `{ws_name}`")
md.append(f"- **Workspace ID:** `{ws_id}`")
md.append(f"- **Wygenerowano (UTC):** `{audit['generated_at_utc']}`")
if isinstance(audit["workspace_details"], dict):
    md.append(f"- **Capacity ID:** `{audit['workspace_details'].get('capacityId')}` | **Type:** `{audit['workspace_details'].get('type')}`")

md.append("\n## 1. Integracja Git")
md.append("```json\n" + json.dumps({"connection": audit["git_connection"], "status": audit["git_status"]}, indent=2, ensure_ascii=False) + "\n```")

md.append("\n## 2. Inwentarz artefaktów")
md.append("| Typ | Nazwa | ID | Opis |")
md.append("|---|---|---|---|")
for it in sorted(items, key=lambda x: (x.get("type", ""), x.get("displayName", ""))):
    desc = (it.get("description") or "").replace("\n", " ")[:120]
    md.append(f"| {it.get('type')} | `{it.get('displayName')}` | `{it.get('id')}` | {desc} |")

md.append("\n## 3. Lakehouse'y, tabele Delta i Shortcuts")
for lh in audit["lakehouses"]:
    md.append(f"\n### Lakehouse: `{lh['name']}` (`{lh['id']}`)")
    props = (lh.get("metadata") or {}).get("properties", {})
    md.append(f"- **Default Schema (Schemas enabled):** `{props.get('defaultSchema')}`")
    sql_ep = props.get("sqlEndpointProperties", {})
    if sql_ep:
        md.append(f"- **SQL Endpoint status:** `{sql_ep.get('provisioningStatus')}` | `{sql_ep.get('connectionString')}`")

    md.append("\n**Shortcuts:**")
    if lh["shortcuts"]:
        md.append("```json\n" + json.dumps(lh["shortcuts"], indent=2, ensure_ascii=False) + "\n```")
    else:
        md.append("_Brak shortcuts._")

    md.append("\n**Tabele:**")
    for t in lh["tables"]:
        if "error" in t:
            md.append(f"- Błąd listowania tabel: `{t['error']}`")
            continue
        rc = t.get("row_count", "n/d")
        md.append(f"- **`{t.get('name')}`** | type: `{t.get('type')}` | format: `{t.get('format')}` | rows: `{rc}`")
        if t.get("schema_columns"):
            cols_str = ", ".join([f"{c['name']}:{c['type']}" for c in t["schema_columns"]])
            md.append(f"  - Kolumny ({len(t['schema_columns'])}): `{cols_str}`")
        if t.get("spark_inspection_error"):
            md.append(f"  - Spark error: `{t['spark_inspection_error']}`")

md.append("\n## 4. Data Pipelines")
if not audit["pipelines"]:
    md.append("_Brak Data Pipelines w workspace._")
for pl in audit["pipelines"]:
    md.append(f"\n### Pipeline: `{pl['name']}` (`{pl['id']}`)")
    md.append("```json\n" + json.dumps(pl.get("definition") or pl.get("error"), indent=2, ensure_ascii=False) + "\n```")

md.append("\n## 5. Modele semantyczne (Direct Lake / Import / DAX / Relacje)")
for sm in audit["semantic_models"]:
    md.append(f"\n### Semantic Model: `{sm['name']}` (`{sm['id']}`)")
    if sm["refresh_history"]:
        md.append("**Ostatnie odświeżenia:**")
        md.append("```json\n" + json.dumps(sm["refresh_history"], indent=2, ensure_ascii=False) + "\n```")
    if isinstance(sm["sempy_tables"], list):
        md.append(f"**Tabele (TOM - {len(sm['sempy_tables'])}):**")
        md.append("```json\n" + json.dumps(sm["sempy_tables"], indent=2, ensure_ascii=False) + "\n```")
    if isinstance(sm["sempy_relationships"], list):
        md.append(f"**Relacje (TOM - {len(sm['sempy_relationships'])}):**")
        md.append("```json\n" + json.dumps(sm["sempy_relationships"], indent=2, ensure_ascii=False) + "\n```")
    if isinstance(sm["sempy_measures"], list):
        md.append(f"**Miary DAX (TOM - {len(sm['sempy_measures'])}):**")
        md.append("```json\n" + json.dumps(sm["sempy_measures"], indent=2, ensure_ascii=False) + "\n```")
    if isinstance(sm["sempy_columns"], list):
        md.append(f"**Kolumny (TOM - {len(sm['sempy_columns'])}):**")
        md.append("```json\n" + json.dumps(sm["sempy_columns"], indent=2, ensure_ascii=False) + "\n```")
    if sm["tmdl_parts"]:
        md.append("**Pliki TMDL (`getDefinition`):**")
        for p_path in sorted(sm["tmdl_parts"].keys()):
            if p_path == "diagramLayout.json":
                continue
            md.append(f"\n#### `{p_path}`")
            md.append("```\n" + sm["tmdl_parts"][p_path].strip() + "\n```")
    elif sm["tmdl_error"]:
        md.append(f"- Uwaga TMDL `getDefinition`: `{sm['tmdl_error']}`")

md.append("\n## 6. Raporty Power BI")
for rp in audit["reports"]:
    md.append(f"\n### Report: `{rp['name']}` (`{rp['id']}`)")
    md.append("```json\n" + json.dumps(rp.get("summary") or rp.get("error"), indent=2, ensure_ascii=False) + "\n```")

md.append("\n## 7. Notebooki (kod i metadane)")
for nb in audit["notebooks"]:
    md.append(f"\n### Notebook: `{nb['name']}` (`{nb['id']}`)")
    if nb.get("error"):
        md.append(f"- Błąd pobrania definicji: `{nb['error']}`")
        continue
    parsed = nb.get("parsed", {})
    md.append(f"- Format definicji: `{parsed.get('format')}`")
    if parsed.get("metadata"):
        md.append("- Metadane:\n```json\n" + json.dumps(parsed["metadata"], indent=2, ensure_ascii=False) + "\n```")
    if INCLUDE_FULL_NOTEBOOK_CODE:
        if "raw_script" in parsed:
            md.append("```python\n" + parsed["raw_script"].strip() + "\n```")
        elif "cells" in parsed:
            for c in parsed["cells"]:
                lang = "markdown" if c["cell_type"] == "markdown" else "python"
                md.append(f"\n**Komórka {c['index']} ({c['cell_type']}):**")
                md.append(f"```{lang}\n{c['source'].strip()}\n```")

if audit["other_items_definitions"]:
    md.append("\n## 8. Pozostałe artefakty")
    md.append("```json\n" + json.dumps(audit["other_items_definitions"], indent=2, ensure_ascii=False) + "\n```")

md_text = "\n".join(md)
safe_ws_name = re.sub(r"[^A-Za-z0-9._-]+", "_", ws_name).strip("_") or ws_id
md_filename = f"fabric_audit_{safe_ws_name}.md"
json_filename = f"fabric_audit_{safe_ws_name}.json"

# ------------------------------------------------------------------------------
# 5. ZAPIS I POBRANIE WYNIKU
# ------------------------------------------------------------------------------
saved_paths = []
lh_files_dir = Path("/lakehouse/default/Files")
if SAVE_TO_ATTACHED_LAKEHOUSE and lh_files_dir.exists():
    out_dir = lh_files_dir / "_audit_export"
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / md_filename).write_text(md_text, encoding="utf-8")
    (out_dir / json_filename).write_text(json.dumps(audit, indent=2, ensure_ascii=False), encoding="utf-8")
    saved_paths.append(str(out_dir / md_filename))
    saved_paths.append(str(out_dir / json_filename))

print("\n" + "=" * 70)
print("AUDYT ZAKOŃCZONY POMYŚLNIE")
print(f"Rozmiar raportu Markdown: {len(md_text):,} znaków")
if saved_paths:
    print("Zapisano również w Lakehouse:")
    for p in saved_paths:
        print(f"  -> {p}")
print("=" * 70)

# Bezpośredni przycisk pobierania pliku .md w oknie Notebooka (działa bez Lakehouse'a)
b64_md = base64.b64encode(md_text.encode("utf-8")).decode("ascii")
download_html = f"""
<div style="padding:12px; border:1px solid #0078d4; border-radius:8px; background:#f3f9ff; font-family:Segoe UI, sans-serif;">
  <strong style="color:#004578;">Gotowy raport audytowy ({len(md_text):,} znaków):</strong><br><br>
  <a download="{md_filename}" href="data:text/markdown;charset=utf-8;base64,{b64_md}"
     style="display:inline-block; padding:8px 16px; background:#0078d4; color:#ffffff; text-decoration:none; border-radius:6px; font-weight:600;">
     Pobierz {md_filename}
  </a>
</div>
"""
display(HTML(download_html))

# METADATA ********************

# META {
# META   "language": "python",
# META   "language_group": "synapse_pyspark"
# META }
