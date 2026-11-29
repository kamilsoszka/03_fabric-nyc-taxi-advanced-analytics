# Fabric notebook source

# METADATA ********************

# META {
# META   "kernel_info": {
# META     "name": "synapse_pyspark"
# META   },
# META   "dependencies": {}
# META }

# CELL ********************

# ==============================================================================
# NYC Taxi Report Builder (Semantic Model RANKX Fix + 6-Page PBIR Report)
# Idempotent deployment via Microsoft Fabric REST API
# ==============================================================================

import base64
import hashlib
import json
import sempy.fabric as fabric

SM_NAME = "NYC Taxi Analytics"
REPORT_NAME = "NYC Taxi Advanced Analytics"

SCHEMA_PAGE = "https://developer.microsoft.com/json-schemas/fabric/item/report/definition/page/2.1.0/schema.json"
SCHEMA_PAGES = "https://developer.microsoft.com/json-schemas/fabric/item/report/definition/pagesMetadata/1.1.0/schema.json"
SCHEMA_VISUAL = "https://developer.microsoft.com/json-schemas/fabric/item/report/definition/visualContainer/2.15.0/schema.json"

client = fabric.FabricRestClient()
ws_id = fabric.get_workspace_id()
ws_name = fabric.resolve_workspace_name(ws_id)
items = client.get(f"v1/workspaces/{ws_id}/items").json().get("value", [])

sm_id = next(i["id"] for i in items if i["type"] == "SemanticModel" and i["displayName"] == SM_NAME)
rp_id = next(i["id"] for i in items if i["type"] == "Report" and i["displayName"] == REPORT_NAME)
print(f"Workspace: {ws_name} ({ws_id})")
print(f"SemanticModel: {SM_NAME} ({sm_id}) | Report: {REPORT_NAME} ({rp_id})")

# ------------------------------------------------------------------------------
# 1. Poprawka miar RANKX (HASONEVALUE, aby wiersz Total nie pokazywał '1')
# ------------------------------------------------------------------------------
sm_resp = client.post(f"v1/workspaces/{ws_id}/items/{sm_id}/getDefinition?format=TMDL", lro_wait=True)
sm_resp.raise_for_status()

sm_parts = {
    p["path"]: base64.b64decode(p["payload"]).decode("utf-8")
    for p in sm_resp.json()["definition"]["parts"]
    if p.get("payloadType") == "InlineBase64" and p.get("payload")
}

measures_tmdl = sm_parts["definition/tables/_Measures.tmdl"]
updated_tmdl = measures_tmdl.replace(
    "NOT ISBLANK ( [Recorded Revenue] ),\n\t\t\t    RANKX (\n\t\t\t        ALLSELECTED ( fact_TripAnalytics[PaymentType] )",
    "HASONEVALUE ( fact_TripAnalytics[PaymentType] ) && NOT ISBLANK ( [Recorded Revenue] ),\n\t\t\t    RANKX (\n\t\t\t        ALLSELECTED ( fact_TripAnalytics[PaymentType] )",
).replace(
    "NOT ISBLANK ( [Recorded Revenue] ),\n\t\t\t    RANKX (\n\t\t\t        ALLSELECTED ( Geography[County] )",
    "HASONEVALUE ( Geography[County] ) && NOT ISBLANK ( [Recorded Revenue] ),\n\t\t\t    RANKX (\n\t\t\t        ALLSELECTED ( Geography[County] )",
)

if updated_tmdl != measures_tmdl:
    sm_parts["definition/tables/_Measures.tmdl"] = updated_tmdl
    sm_payload = [
        {
            "path": path,
            "payload": base64.b64encode(content.encode("utf-8")).decode("ascii"),
            "payloadType": "InlineBase64",
        }
        for path, content in sorted(sm_parts.items())
    ]
    client.post(
        f"v1/workspaces/{ws_id}/items/{sm_id}/updateDefinition",
        json={"definition": {"parts": sm_payload}},
        lro_wait=True,
    ).raise_for_status()
    print("Zaktualizowano miary RANKX o HASONEVALUE.")
else:
    print("Miary RANKX już zawierają HASONEVALUE (pomijam aktualizację modelu).")

# ------------------------------------------------------------------------------
# 2. Pobranie bazy PBIR i przebudowa 6-stronicowego raportu
# ------------------------------------------------------------------------------
rp_resp = client.post(f"v1/workspaces/{ws_id}/items/{rp_id}/getDefinition", lro_wait=True)
rp_resp.raise_for_status()

base_parts = {}
for p in rp_resp.json()["definition"]["parts"]:
    path = p["path"]
    if not path.startswith("definition/pages/"):
        base_parts[path] = base64.b64decode(p["payload"]).decode("utf-8")

base_parts["definition.pbir"] = json.dumps(
    {
        "$schema": "https://developer.microsoft.com/json-schemas/fabric/item/report/definitionProperties/2.0.0/schema.json",
        "version": "4.0",
        "datasetReference": {
            "byConnection": {
                "connectionString": (
                    f'Data Source="powerbi://api.powerbi.com/v1.0/myorg/{ws_name}";'
                    f'initial catalog="{SM_NAME}";integrated security=ClaimsToken;semanticmodelid={sm_id}'
                )
            }
        },
    },
    indent=2,
)


def uid(seed: str) -> str:
    return hashlib.sha1(seed.encode("utf-8")).hexdigest()[:20]


def col_proj(entity: str, prop: str, active: bool = False, fmt: str = None, display_name: str = None) -> dict:
    obj = {
        "field": {"Column": {"Expression": {"SourceRef": {"Entity": entity}}, "Property": prop}},
        "queryRef": f"{entity}.{prop}",
        "nativeQueryRef": prop,
    }
    if active:
        obj["active"] = True
    if fmt:
        obj["format"] = fmt
    if display_name:
        obj["displayName"] = display_name
    return obj


def meas_proj(prop: str, display_name: str = None) -> dict:
    obj = {
        "field": {"Measure": {"Expression": {"SourceRef": {"Entity": "_Measures"}}, "Property": prop}},
        "queryRef": f"_Measures.{prop}",
        "nativeQueryRef": prop,
    }
    if display_name:
        obj["displayName"] = display_name
    return obj


def title_vco(title_text: str) -> dict:
    escaped = title_text.replace("'", "''")
    return {
        "title": [
            {
                "properties": {
                    "show": {"expr": {"Literal": {"Value": "true"}}},
                    "text": {"expr": {"Literal": {"Value": f"'{escaped}'"}}},
                    "alignment": {"expr": {"Literal": {"Value": "'center'"}}},
                }
            }
        ],
        "subTitle": [{"properties": {"show": {"expr": {"Literal": {"Value": "false"}}}}}],
    }


def make_visual(vid: str, x: int, y: int, w: int, h: int, z: int, vtype: str, query_state=None, sort_def=None, objects=None, vco=None, sync_group=None) -> dict:
    visual_obj = {"visualType": vtype, "drillFilterOtherVisuals": True}
    if query_state is not None:
        visual_obj["query"] = {"queryState": query_state}
        if sort_def is not None:
            visual_obj["query"]["sortDefinition"] = sort_def
    if objects:
        visual_obj["objects"] = objects
    if vco:
        visual_obj["visualContainerObjects"] = vco
    if sync_group:
        visual_obj["syncGroup"] = sync_group

    return {
        "$schema": SCHEMA_VISUAL,
        "name": vid,
        "position": {"x": x, "y": y, "z": z, "height": h, "width": w, "tabOrder": z},
        "visual": visual_obj,
    }


def make_page_navigator(page_id: str) -> dict:
    return make_visual(uid(f"{page_id}_nav"), 20, 12, 1110, 34, 10, "pageNavigator")


def make_clear_button(page_id: str) -> dict:
    return make_visual(
        uid(f"{page_id}_clear"), 1140, 12, 120, 34, 11, "actionButton",
        objects={
            "text": [
                {"properties": {"show": {"expr": {"Literal": {"Value": "true"}}}}},
                {"properties": {"text": {"expr": {"Literal": {"Value": "'Clear Filters'"}}}}},
            ]
        },
        vco={
            "visualLink": [
                {
                    "properties": {
                        "show": {"expr": {"Literal": {"Value": "true"}}},
                        "type": {"expr": {"Literal": {"Value": "'ClearAllSlicers'"}}},
                    }
                }
            ]
        },
    )


def make_slicer(page_id: str, entity: str, prop: str, x: int, y: int, w: int, h: int, z: int) -> dict:
    return make_visual(
        uid(f"{page_id}_slicer_{entity}_{prop}"), x, y, w, h, z, "listSlicer",
        query_state={"Values": {"projections": [col_proj(entity, prop, active=True)]}},
        objects={
            "general": [{"properties": {}}],
            "selection": [
                {
                    "properties": {
                        "singleSelect": {"expr": {"Literal": {"Value": "false"}}},
                        "selectAllCheckboxEnabled": {"expr": {"Literal": {"Value": "true"}}},
                    }
                }
            ],
            "data": [{"properties": {"dropdownMode": {"expr": {"Literal": {"Value": "true"}}}}}],
            "actionState": [{"properties": {"isSelectionIconAdvanced": {"expr": {"Literal": {"Value": "false"}}}}}],
            "selectedOnly": [{"properties": {"show": {"expr": {"Literal": {"Value": "true"}}}}}],
        },
        sync_group={"groupName": prop, "fieldChanges": True, "filterChanges": True},
    )


def make_kpi_card(page_id: str, measure_specs: list) -> dict:
    # measure_specs: list of (measure_name, short_label)
    return make_visual(
        uid(f"{page_id}_kpi"), 20, 54, 910, 78, 0, "cardVisual",
        query_state={"Data": {"projections": [meas_proj(m, display_name=lbl) for m, lbl in measure_specs]}},
    )


def make_line_chart(vid: str, x: int, y: int, w: int, h: int, z: int, cat_entity: str, cat_prop: str, measures: list, title: str, area: bool = True) -> dict:
    return make_visual(
        vid, x, y, w, h, z, "lineChart",
        query_state={
            "Category": {"projections": [col_proj(cat_entity, cat_prop, active=True)]},
            "Y": {"projections": [meas_proj(m) for m in measures]},
        },
        objects={
            "lineStyles": [{"properties": {"areaShow": {"expr": {"Literal": {"Value": "true" if area else "false"}}}}}],
            "valueAxis": [{"properties": {"gridlineShow": {"expr": {"Literal": {"Value": "false"}}}, "show": {"expr": {"Literal": {"Value": "false"}}}}}],
            "seriesLabels": [{"properties": {"show": {"expr": {"Literal": {"Value": "false"}}}}}],
            "labels": [{"properties": {"show": {"expr": {"Literal": {"Value": "true"}}}}}],
        },
        vco=title_vco(title),
    )


def make_bar_or_col(vid: str, vtype: str, x: int, y: int, w: int, h: int, z: int, cat_entity: str, cat_prop: str, measures: list, title: str, sort_by: str = None, show_labels: bool = True) -> dict:
    sort_def = None
    if sort_by:
        sort_def = {
            "sort": [{"field": {"Measure": {"Expression": {"SourceRef": {"Entity": "_Measures"}}, "Property": sort_by}}, "direction": "Descending"}],
            "isDefaultSort": True,
        }
    return make_visual(
        vid, x, y, w, h, z, vtype,
        query_state={
            "Category": {"projections": [col_proj(cat_entity, cat_prop, active=True)]},
            "Y": {"projections": [meas_proj(m) for m in measures]},
        },
        sort_def=sort_def,
        objects={
            "labels": [{"properties": {"show": {"expr": {"Literal": {"Value": "true" if show_labels else "false"}}}}}],
            "valueAxis": [{"properties": {"gridlineShow": {"expr": {"Literal": {"Value": "false"}}}}}],
        },
        vco=title_vco(title),
    )


def make_combo_chart(vid: str, x: int, y: int, w: int, h: int, z: int, cat_entity: str, cat_prop: str, col_measure: str, line_measure: str, title: str) -> dict:
    return make_visual(
        vid, x, y, w, h, z, "lineClusteredColumnComboChart",
        query_state={
            "Category": {"projections": [col_proj(cat_entity, cat_prop, active=True)]},
            "Y": {"projections": [meas_proj(col_measure)]},
            "Y2": {"projections": [meas_proj(line_measure)]},
        },
        objects={
            "labels": [{"properties": {"show": {"expr": {"Literal": {"Value": "true"}}}}}],
            "valueAxis": [{"properties": {"gridlineShow": {"expr": {"Literal": {"Value": "false"}}}}}],
        },
        vco=title_vco(title),
    )


def make_donut(vid: str, x: int, y: int, w: int, h: int, z: int, cat_entity: str, cat_prop: str, measure: str, title: str) -> dict:
    return make_visual(
        vid, x, y, w, h, z, "donutChart",
        query_state={
            "Category": {"projections": [col_proj(cat_entity, cat_prop, active=True)]},
            "Y": {"projections": [meas_proj(measure)]},
        },
        objects={"labels": [{"properties": {"show": {"expr": {"Literal": {"Value": "true"}}}}}]},
        vco=title_vco(title),
    )


def make_table(vid: str, x: int, y: int, w: int, h: int, z: int, projections: list, col_widths: list, title: str = None) -> dict:
    width_rules = [
        {
            "properties": {"value": {"expr": {"Literal": {"Value": f"{cw}D"}}}},
            "selector": {"metadata": qref},
        }
        for qref, cw in col_widths
    ]
    return make_visual(
        vid, x, y, w, h, z, "tableEx",
        query_state={"Values": {"projections": projections}},
        objects={"columnWidth": width_rules, "columnHeaders": [{"properties": {}}]},
        vco=title_vco(title) if title else None,
    )


P1 = "05ef640f00cc430a77e1"  # Executive Overview
P2 = "2e1c16fe3a7bd0a03c12"  # Operational Analysis
P3 = "2830c2aa205ec679b079"  # Financial & Data Quality
P4 = "99f20d07e58aa7bb66b0"  # Weather Impact
P5 = "dcc517ecd786dd85ac38"  # Geographic Analysis
P6 = "0f603dacca76ab6dee23"  # Detailed Analysis

pages_spec = [
    (
        P1,
        "Executive Overview",
        [
            make_page_navigator(P1),
            make_clear_button(P1),
            make_kpi_card(P1, [
                ("Total Trips", "Total Trips"),
                ("Recorded Revenue", "Recorded Rev"),
                ("Average Trip Amount", "Avg Trip Amt"),
                ("Revenue per Mile", "Rev / Mile"),
                ("Reconciliation Rate", "Reconciled %"),
            ]),
            make_slicer(P1, "Date", "MonthYear", 940, 54, 155, 78, 8),
            make_slicer(P1, "Geography", "County", 1105, 54, 155, 78, 9),
            make_line_chart(uid(f"{P1}_line"), 20, 142, 1240, 272, 1, "Date", "MonthYear", ["Recorded Revenue"], "Monthly Recorded Revenue"),
            make_bar_or_col(uid(f"{P1}_pay_rev"), "clusteredBarChart", 20, 426, 406, 278, 2, "fact_TripAnalytics", "PaymentType", ["Recorded Revenue"], "Revenue by Payment Type", "Recorded Revenue"),
            make_donut(uid(f"{P1}_pay_trips"), 437, 426, 406, 278, 3, "fact_TripAnalytics", "PaymentType", "Total Trips", "Trips by Payment Type"),
            make_bar_or_col(uid(f"{P1}_county_rev"), "clusteredBarChart", 854, 426, 406, 278, 4, "Geography", "County", ["Recorded Revenue"], "Revenue by Pickup County", "Recorded Revenue"),
        ],
    ),
    (
        P2,
        "Operational Analysis",
        [
            make_page_navigator(P2),
            make_clear_button(P2),
            make_kpi_card(P2, [
                ("Total Trips", "Total Trips"),
                ("Total Distance Miles", "Total Miles"),
                ("Average Distance Miles", "Avg Miles"),
                ("Average Duration Minutes", "Avg Minutes"),
                ("Average Speed MPH", "Avg MPH"),
            ]),
            make_slicer(P2, "Date", "MonthYear", 940, 54, 155, 78, 8),
            make_slicer(P2, "Geography", "County", 1105, 54, 155, 78, 9),
            make_line_chart(uid(f"{P2}_line"), 20, 142, 1240, 272, 1, "Date", "MonthYear", ["Total Trips"], "Monthly Trip Volume"),
            make_bar_or_col(uid(f"{P2}_tod"), "clusteredBarChart", 20, 426, 406, 278, 2, "Time", "DayTimeBucket", ["Total Trips"], "Trips by Time of Day", "Total Trips"),
            make_bar_or_col(uid(f"{P2}_dur"), "clusteredBarChart", 437, 426, 406, 278, 3, "Geography", "County", ["Average Duration Minutes"], "Average Trip Duration (min) by Pickup County", "Average Duration Minutes"),
            make_bar_or_col(uid(f"{P2}_dow"), "clusteredColumnChart", 854, 426, 406, 278, 4, "Date", "DayName", ["Total Trips"], "Trips by Day of Week"),
        ],
    ),
    (
        P3,
        "Financial & Data Quality",
        [
            make_page_navigator(P3),
            make_clear_button(P3),
            make_kpi_card(P3, [
                ("Recorded Revenue", "Recorded Rev"),
                ("Calculated Revenue", "Calculated Rev"),
                ("Reconciliation Difference", "Reconcil. Diff"),
                ("Reconciled Trips", "Reconciled"),
                ("Exception Rate", "Exception %"),
            ]),
            make_slicer(P3, "Date", "MonthYear", 940, 54, 155, 78, 8),
            make_slicer(P3, "Geography", "County", 1105, 54, 155, 78, 9),
            make_bar_or_col(uid(f"{P3}_rec_calc"), "clusteredColumnChart", 20, 142, 1240, 272, 1, "fact_TripAnalytics", "PaymentType", ["Recorded Revenue", "Calculated Revenue"], "Recorded vs Calculated Revenue by Payment Type"),
            make_bar_or_col(uid(f"{P3}_exc_pay"), "clusteredBarChart", 20, 426, 615, 278, 2, "fact_TripAnalytics", "PaymentType", ["Exception Trips"], "Reconciliation Exceptions by Payment Type", "Exception Trips"),
            make_line_chart(uid(f"{P3}_exc_rate"), 645, 426, 615, 278, 3, "Date", "MonthYear", ["Exception Rate"], "Exception Rate by Month", area=False),
        ],
    ),
    (
        P4,
        "Weather Impact",
        [
            make_page_navigator(P4),
            make_clear_button(P4),
            make_kpi_card(P4, [
                ("Total Trips", "Total Trips"),
                ("Rainy Day Trips", "Rainy Trips"),
                ("Dry Day Trips", "Dry Trips"),
                ("Average Temperature (F)", "Avg Temp (°F)"),
                ("Average Precipitation (in)", "Avg Precip (in)"),
            ]),
            make_slicer(P4, "Date", "MonthYear", 940, 54, 155, 78, 8),
            make_slicer(P4, "Geography", "County", 1105, 54, 155, 78, 9),
            make_combo_chart(uid(f"{P4}_temp"), 20, 142, 1240, 272, 1, "Date", "MonthYear", "Total Trips", "Average Temperature (F)", "Monthly Trips & Average Temperature (F)"),
            make_combo_chart(uid(f"{P4}_precip"), 20, 426, 615, 278, 2, "Date", "MonthYear", "Recorded Revenue", "Average Precipitation (in)", "Monthly Revenue & Average Precipitation (in)"),
            make_bar_or_col(uid(f"{P4}_rain_dry"), "clusteredColumnChart", 645, 426, 615, 278, 3, "Geography", "County", ["Rainy Day Trips", "Dry Day Trips"], "Rainy vs Dry Day Trips by Pickup County"),
        ],
    ),
    (
        P5,
        "Geographic Analysis",
        [
            make_page_navigator(P5),
            make_clear_button(P5),
            make_kpi_card(P5, [
                ("Recorded Revenue", "Pickup Rev"),
                ("Revenue by Dropoff Geography", "Dropoff Rev"),
                ("Total Trips", "Pickup Trips"),
                ("Trips by Dropoff Geography", "Dropoff Trips"),
                ("Tip Rate", "Tip Rate"),
            ]),
            make_slicer(P5, "Date", "MonthYear", 940, 54, 155, 78, 8),
            make_slicer(P5, "Geography", "County", 1105, 54, 155, 78, 9),
            make_bar_or_col(uid(f"{P5}_pick_drop"), "clusteredBarChart", 20, 142, 615, 272, 1, "Geography", "County", ["Recorded Revenue", "Revenue by Dropoff Geography"], "Pickup vs Dropoff Revenue by County (USERELATIONSHIP)", "Recorded Revenue", show_labels=False),
            make_bar_or_col(uid(f"{P5}_avg_amt"), "clusteredBarChart", 645, 142, 615, 272, 2, "Geography", "County", ["Average Trip Amount"], "Average Trip Amount by Pickup County", "Average Trip Amount"),
            make_bar_or_col(uid(f"{P5}_dur"), "clusteredColumnChart", 20, 426, 615, 278, 3, "Geography", "County", ["Average Duration Minutes"], "Average Trip Duration (min) by Pickup County", "Average Duration Minutes"),
            make_table(
                uid(f"{P5}_rank_tbl"), 645, 426, 615, 278, 4,
                [
                    col_proj("Geography", "County", display_name="County"),
                    meas_proj("Pickup County Rank by Revenue", display_name="Rank"),
                    meas_proj("Recorded Revenue", display_name="Pickup Rev"),
                    meas_proj("Revenue by Dropoff Geography", display_name="Dropoff Rev"),
                    meas_proj("Average Speed MPH", display_name="Avg MPH"),
                ],
                col_widths=[
                    ("Geography.County", 145),
                    ("_Measures.Pickup County Rank by Revenue", 65),
                    ("_Measures.Recorded Revenue", 125),
                    ("_Measures.Revenue by Dropoff Geography", 125),
                    ("_Measures.Average Speed MPH", 95),
                ],
                title="County Revenue Ranking & Dropoff Comparison",
            ),
        ],
    ),
    (
        P6,
        "Detailed Analysis",
        [
            make_page_navigator(P6),
            make_clear_button(P6),
            make_slicer(P6, "Date", "MonthYear", 20, 54, 406, 52, 1),
            make_slicer(P6, "Geography", "County", 437, 54, 406, 52, 2),
            make_slicer(P6, "fact_TripAnalytics", "PaymentType", 854, 54, 406, 52, 3),
            make_table(
                uid(f"{P6}_detail_tbl"), 20, 116, 1240, 588, 0,
                [
                    col_proj("Date", "Date", fmt="MM/dd/yyyy", display_name="Date"),
                    col_proj("Geography", "County", display_name="County"),
                    col_proj("fact_TripAnalytics", "PaymentType", display_name="Payment"),
                    meas_proj("Total Trips", display_name="Trips"),
                    meas_proj("Recorded Revenue", display_name="Recorded Rev"),
                    meas_proj("Calculated Revenue", display_name="Calculated Rev"),
                    meas_proj("Reconciliation Difference", display_name="Diff"),
                    meas_proj("Average Trip Amount", display_name="Avg Trip"),
                    meas_proj("Average Distance Miles", display_name="Avg Miles"),
                    meas_proj("Average Duration Minutes", display_name="Avg Min"),
                ],
                col_widths=[
                    ("Date.Date", 100),
                    ("Geography.County", 150),
                    ("fact_TripAnalytics.PaymentType", 110),
                    ("_Measures.Total Trips", 80),
                    ("_Measures.Recorded Revenue", 125),
                    ("_Measures.Calculated Revenue", 125),
                    ("_Measures.Reconciliation Difference", 90),
                    ("_Measures.Average Trip Amount", 105),
                    ("_Measures.Average Distance Miles", 105),
                    ("_Measures.Average Duration Minutes", 105),
                ],
            ),
        ],
    ),
]

final_parts = dict(base_parts)
final_parts["definition/pages/pages.json"] = json.dumps(
    {"$schema": SCHEMA_PAGES, "pageOrder": [p[0] for p in pages_spec], "activePageName": P1},
    indent=2,
)

for page_id, display_name, visuals in pages_spec:
    final_parts[f"definition/pages/{page_id}/page.json"] = json.dumps(
        {
            "$schema": SCHEMA_PAGE,
            "name": page_id,
            "displayName": display_name,
            "displayOption": "FitToPage",
            "height": 720,
            "width": 1280,
        },
        indent=2,
    )
    for v in visuals:
        final_parts[f"definition/pages/{page_id}/visuals/{v['name']}/visual.json"] = json.dumps(v, indent=2)

payload_parts = [
    {
        "path": path,
        "payload": base64.b64encode(content.encode("utf-8")).decode("ascii"),
        "payloadType": "InlineBase64",
    }
    for path, content in sorted(final_parts.items())
]

upd = client.post(
    f"v1/workspaces/{ws_id}/items/{rp_id}/updateDefinition",
    json={"definition": {"parts": payload_parts}},
    lro_wait=True,
)
upd.raise_for_status()
print(f"SUKCES! Zaktualizowano raport PBIR ({len(payload_parts)} plików).")

# METADATA ********************

# META {
# META   "language": "python",
# META   "language_group": "synapse_pyspark"
# META }
