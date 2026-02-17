"""
Fetch MLIT building starts statistics for Kyoto using e-Stat when available.

Primary target:
  - Building starts (construction start date, use category, floor area)
  - Geographic breakdown for Kyoto Prefecture / Kyoto City if available

Fallback behavior:
  - If ESTAT_APP_ID is not set or API fails, load optional local source file:
      data/mlit_building_starts_source.csv
  - If no source exists, emit an empty but valid dataset with uncertainty flags.

Output:
  data/mlit_building_starts_raw.json
"""

import csv
import json
import os
import re
import sys
from datetime import datetime

import requests

sys.stdout.reconfigure(encoding="utf-8", line_buffering=True)

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA_DIR = os.path.join(BASE_DIR, "data")
OUTPUT_PATH = os.path.join(DATA_DIR, "mlit_building_starts_raw.json")
LOCAL_SOURCE_CSV = os.path.join(DATA_DIR, "mlit_building_starts_source.csv")

ESTAT_LIST_URL = "https://api.e-stat.go.jp/rest/3.0/app/json/getStatsList"
ESTAT_DATA_URL = "https://api.e-stat.go.jp/rest/3.0/app/json/getStatsData"
KYOTO_PREF_CODES = {"26", "26000"}


def parse_month(s):
    if not s:
        return None
    txt = str(s).strip()
    m = re.search(r"(\d{4})[-/年]?(\d{1,2})", txt)
    if not m:
        return None
    year = int(m.group(1))
    month = int(m.group(2))
    if 1 <= month <= 12:
        return f"{year:04d}-{month:02d}"
    return None


def normalize_category(raw):
    t = (raw or "").strip().lower()
    jp = raw or ""
    if any(k in t for k in ["hotel", "lodging", "ryokan", "inn"]) or any(
        k in jp for k in ["ホテル", "旅館", "宿泊", "簡易宿所", "宿舎"]
    ):
        return "accommodation_related"
    if any(k in t for k in ["residential", "apartment", "house"]) or any(
        k in jp for k in ["住宅", "共同住宅", "専用住宅"]
    ):
        return "residential"
    if any(k in t for k in ["commercial", "office", "retail", "mixed"]) or any(
        k in jp for k in ["商業", "業務", "店舗", "事務所", "複合"]
    ):
        return "commercial_mixed_use"
    return "other"


def safe_float(v, default=0.0):
    if v is None:
        return default
    s = str(v).replace(",", "").strip()
    if s in {"", "-", "x", "***"}:
        return default
    try:
        return float(s)
    except ValueError:
        return default


def load_local_csv():
    if not os.path.isfile(LOCAL_SOURCE_CSV):
        return []

    records = []
    with open(LOCAL_SOURCE_CSV, "r", encoding="utf-8-sig") as f:
        reader = csv.DictReader(f)
        for row in reader:
            period = parse_month(
                row.get("period")
                or row.get("construction_start_date")
                or row.get("start_month")
                or row.get("month")
            )
            if not period:
                continue

            area = safe_float(row.get("floor_area_m2") or row.get("floor_area"))
            raw_category = row.get("building_type") or row.get("category") or ""
            norm = normalize_category(raw_category)
            pref_code = str(row.get("pref_code") or row.get("cdArea") or "")
            city = row.get("city") or row.get("municipality") or ""

            records.append(
                {
                    "period": period,
                    "pref_code": pref_code,
                    "city": city,
                    "raw_category": raw_category,
                    "normalized_category": norm,
                    "floor_area_m2": area,
                    "source": "local_csv",
                }
            )
    return records


def fetch_estat_building_starts(app_id):
    """
    Discover likely building-start tables and parse Kyoto records.

    Notes:
    - e-Stat table schemas vary over time; parser is schema-tolerant and falls
      back to keyword matching for dimensions.
    """
    params = {"appId": app_id, "searchWord": "建築着工 統計", "lang": "J"}
    list_resp = requests.get(ESTAT_LIST_URL, params=params, timeout=30)
    list_resp.raise_for_status()
    tables = (
        list_resp.json()
        .get("GET_STATS_LIST", {})
        .get("DATALIST_INF", {})
        .get("TABLE_INF", [])
    )
    if isinstance(tables, dict):
        tables = [tables]

    scored = []
    for t in tables:
        title = t.get("TITLE", {})
        title_text = title.get("$", "") if isinstance(title, dict) else str(title)
        score = 0
        if "建築着工" in title_text:
            score += 3
        if "月" in title_text:
            score += 2
        if "用途" in title_text or "使途" in title_text:
            score += 1
        if score > 0 and t.get("@id"):
            scored.append((score, t.get("@id"), title_text))
    scored.sort(key=lambda x: -x[0])

    records = []
    for _, table_id, _title in scored[:5]:
        d_params = {
            "appId": app_id,
            "statsDataId": table_id,
            "lang": "J",
            "limit": 100000,
            "startPosition": 1,
        }
        resp = requests.get(ESTAT_DATA_URL, params=d_params, timeout=60)
        resp.raise_for_status()
        payload = resp.json().get("GET_STATS_DATA", {})
        result = payload.get("RESULT", {})
        if str(result.get("STATUS", "1")) != "0":
            continue

        stat_data = payload.get("STATISTICAL_DATA", {})
        class_obj = stat_data.get("CLASS_INF", {}).get("CLASS_OBJ", [])
        if isinstance(class_obj, dict):
            class_obj = [class_obj]

        dim_lookup = {}
        for c in class_obj:
            cid = c.get("@id", "")
            items = c.get("CLASS", [])
            if isinstance(items, dict):
                items = [items]
            dim_lookup[cid] = {i.get("@code", ""): i.get("@name", "") for i in items}

        values = stat_data.get("DATA_INF", {}).get("VALUE", [])
        if isinstance(values, dict):
            values = [values]

        for v in values:
            dims = {}
            for k, code in v.items():
                if not k.startswith("@"):
                    continue
                dim = k[1:]
                if dim in dim_lookup:
                    dims[dim] = dim_lookup[dim].get(code, str(code))

            joined = " ".join(str(x) for x in dims.values())
            if "京都" not in joined and "26000" not in joined and "26" not in joined:
                continue

            period = None
            for dim_name in dims.values():
                period = parse_month(dim_name)
                if period:
                    break
            if not period:
                period = parse_month(v.get("@time"))
            if not period:
                continue

            floor_area_m2 = safe_float(v.get("$"))
            if floor_area_m2 <= 0:
                continue

            raw_category = ""
            for dname in dims.values():
                if any(x in dname for x in ["ホテル", "旅館", "住宅", "商業", "店舗", "事務所", "複合"]):
                    raw_category = dname
                    break

            norm = normalize_category(raw_category)
            pref_code = "26"
            city = "Kyoto"
            records.append(
                {
                    "period": period,
                    "pref_code": pref_code,
                    "city": city,
                    "raw_category": raw_category,
                    "normalized_category": norm,
                    "floor_area_m2": floor_area_m2,
                    "source": f"estat:{table_id}",
                }
            )
    return records


def aggregate(records):
    by_month = {}
    for r in records:
        key = r["period"]
        if key not in by_month:
            by_month[key] = {
                "period": key,
                "accommodation_related_m2": 0.0,
                "residential_m2": 0.0,
                "commercial_mixed_use_m2": 0.0,
                "other_m2": 0.0,
                "record_count": 0,
            }
        bucket = by_month[key]
        cat = r["normalized_category"]
        if cat == "accommodation_related":
            bucket["accommodation_related_m2"] += r["floor_area_m2"]
        elif cat == "residential":
            bucket["residential_m2"] += r["floor_area_m2"]
        elif cat == "commercial_mixed_use":
            bucket["commercial_mixed_use_m2"] += r["floor_area_m2"]
        else:
            bucket["other_m2"] += r["floor_area_m2"]
        bucket["record_count"] += 1

    out = []
    for m in sorted(by_month):
        b = by_month[m]
        b["accommodation_related_m2"] = round(b["accommodation_related_m2"], 2)
        b["residential_m2"] = round(b["residential_m2"], 2)
        b["commercial_mixed_use_m2"] = round(b["commercial_mixed_use_m2"], 2)
        b["other_m2"] = round(b["other_m2"], 2)
        b["total_m2"] = round(
            b["accommodation_related_m2"]
            + b["residential_m2"]
            + b["commercial_mixed_use_m2"]
            + b["other_m2"],
            2,
        )
        out.append(b)
    return out


def main():
    print("=" * 70)
    print("FETCH MLIT BUILDING STARTS (v1.0)")
    print("=" * 70)

    app_id = os.environ.get("ESTAT_APP_ID")
    source_mode = "none"
    uncertainty = "high"
    records = []

    if app_id:
        print("  ESTAT_APP_ID detected. Attempting e-Stat pull...")
        try:
            records = fetch_estat_building_starts(app_id)
            if records:
                source_mode = "estat_api"
                uncertainty = "medium"
                print(f"  e-Stat records parsed: {len(records)}")
        except Exception as e:
            print(f"  WARNING: e-Stat fetch failed: {e}")

    if not records:
        print("  Falling back to local CSV source if present...")
        records = load_local_csv()
        if records:
            source_mode = "local_csv"
            uncertainty = "medium"
            print(f"  Local CSV records parsed: {len(records)}")

    monthly = aggregate(records)
    if not monthly:
        print("  No records available. Emitting empty dataset with uncertainty flag.")
        source_mode = "empty"
        uncertainty = "high"

    output = {
        "version": "1.0",
        "fetched_at": datetime.now().isoformat(timespec="seconds"),
        "source_mode": source_mode,
        "uncertainty": uncertainty,
        "notes": [
            "Use ESTAT_APP_ID for automated e-Stat ingestion.",
            "If no API is available, provide data/mlit_building_starts_source.csv.",
            "Category normalization is heuristic and should be audited quarterly.",
        ],
        "required_fields": [
            "building type", "floor area", "construction start date", "geography"
        ],
        "records": records,
        "monthly_aggregates": monthly,
    }

    with open(OUTPUT_PATH, "w", encoding="utf-8") as f:
        json.dump(output, f, ensure_ascii=False, indent=2)

    print(f"  Output: {OUTPUT_PATH}")
    print("=" * 70)


if __name__ == "__main__":
    main()
