"""
Fetch monthly accommodation occupancy data for Kyoto Prefecture from the
MLIT Accommodation Travel Statistics Survey via the e-Stat API.

Pulls room occupancy rates (客室稼働率) and guest-night counts (延べ宿泊者数)
for Kyoto Prefecture, producing a time series for model calibration.

Requires ESTAT_APP_ID environment variable (free registration at
https://www.e-stat.go.jp/api/).

Usage:
    python scripts/fetch_mlit_occupancy.py
    python scripts/fetch_mlit_occupancy.py --months 36

Output: data/mlit_occupancy.json
"""

import json
import os
import re
import sys
import time
from datetime import datetime

import requests

sys.stdout.reconfigure(encoding="utf-8", line_buffering=True)

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUTPUT_PATH = os.path.join(BASE_DIR, "data", "mlit_occupancy.json")

ESTAT_LIST_URL = "https://api.e-stat.go.jp/rest/3.0/app/json/getStatsList"
ESTAT_DATA_URL = "https://api.e-stat.go.jp/rest/3.0/app/json/getStatsData"

# MLIT Accommodation Travel Statistics Survey
STATS_CODE = "00601020"

# Kyoto Prefecture area code in e-Stat
KYOTO_AREA_CODE = "26000"

# Model's hardcoded monthly occupancy for comparison
MODEL_MONTHLY_OCCUPANCY = {
    1: 58.2, 2: 52.4, 3: 68.5, 4: 82.3, 5: 76.8, 6: 55.1,
    7: 63.4, 8: 71.2, 9: 60.7, 10: 78.9, 11: 83.6, 12: 62.5,
}
MODEL_ANNUAL_OCCUPANCY = {2023: 73.4, 2024: 78.5}


# ---------------------------------------------------------------------------
# e-Stat API helpers
# ---------------------------------------------------------------------------
def estat_get_stats_list(app_id, stats_code, search_word=None):
    """Search for available statistical tables."""
    params = {
        "appId": app_id,
        "statsCode": stats_code,
        "lang": "J",
    }
    if search_word:
        params["searchWord"] = search_word

    resp = requests.get(ESTAT_LIST_URL, params=params, timeout=30)
    resp.raise_for_status()
    data = resp.json()

    result = data.get("GET_STATS_LIST", {}).get("DATALIST_INF", {})
    tables = result.get("TABLE_INF", [])

    # Normalize to list
    if isinstance(tables, dict):
        tables = [tables]

    return tables


def estat_get_stats_data(app_id, stats_data_id, cd_area=None,
                          limit=100000, start_position=1):
    """Fetch statistical data for a specific table."""
    params = {
        "appId": app_id,
        "statsDataId": stats_data_id,
        "lang": "J",
        "limit": limit,
        "startPosition": start_position,
    }
    if cd_area:
        params["cdArea"] = cd_area

    resp = requests.get(ESTAT_DATA_URL, params=params, timeout=60)
    resp.raise_for_status()
    return resp.json()


# ---------------------------------------------------------------------------
# Data parsing
# ---------------------------------------------------------------------------
def parse_estat_response(response_json):
    """Parse e-Stat getStatsData response into structured records.

    e-Stat returns data in a dimensional format:
    - CLASS_INF: metadata about each dimension (tab, cat01, area, time, etc.)
    - DATA_INF: VALUE entries with @code attributes for each dimension
    """
    stat_data = response_json.get("GET_STATS_DATA", {})

    # Extract dimension metadata
    class_inf = stat_data.get("STATISTICAL_DATA", {}).get("CLASS_INF", {})
    class_obj = class_inf.get("CLASS_OBJ", [])
    if isinstance(class_obj, dict):
        class_obj = [class_obj]

    # Build code-to-name lookup per dimension
    dim_lookup = {}
    for dim in class_obj:
        dim_id = dim.get("@id", "")
        classes = dim.get("CLASS", [])
        if isinstance(classes, dict):
            classes = [classes]
        dim_lookup[dim_id] = {
            c.get("@code", ""): c.get("@name", "")
            for c in classes
        }

    # Parse data values
    data_inf = stat_data.get("STATISTICAL_DATA", {}).get("DATA_INF", {})
    values = data_inf.get("VALUE", [])
    if isinstance(values, dict):
        values = [values]

    records = []
    for val in values:
        record = {"value": val.get("$", "")}

        # Map each dimension code to its name
        for key, value in val.items():
            if key.startswith("@"):
                dim_id = key[1:]  # Remove @
                if dim_id in dim_lookup:
                    record[dim_id + "_code"] = value
                    record[dim_id + "_name"] = dim_lookup[dim_id].get(value, value)
                elif dim_id != "unit":
                    record[dim_id] = value

        records.append(record)

    return records, dim_lookup


def extract_occupancy_series(records):
    """Extract monthly occupancy time series from parsed e-Stat records.

    Looks for records where the category indicates room occupancy rate
    (客室稼働率) and extracts the time dimension.
    """
    monthly_data = []

    for rec in records:
        # Check if this is an occupancy rate record
        # e-Stat uses various category dimensions — search for occupancy keywords
        is_occupancy = False
        for key, value in rec.items():
            if "_name" in key and "客室稼働率" in str(value):
                is_occupancy = True
                break
            if "_name" in key and "稼働率" in str(value) and "客室" in str(value):
                is_occupancy = True
                break

        if not is_occupancy:
            continue

        # Extract time period
        time_code = rec.get("time_code", rec.get("cat02_code", ""))
        time_name = rec.get("time_name", rec.get("cat02_name", ""))

        # Parse time code — e-Stat uses formats like "2024000101" (Jan 2024)
        # or "2024001" or "202401" etc.
        year = None
        month = None

        # Try YYYYMM pattern in code
        if re.match(r'^\d{6}', time_code):
            year = int(time_code[:4])
            month = int(time_code[4:6])
        elif re.match(r'^\d{10}', time_code):
            year = int(time_code[:4])
            month_part = time_code[6:8]
            if month_part.isdigit():
                month = int(month_part)
        # Try extracting from name (e.g., "2024年1月")
        if not year or not month:
            m = re.search(r'(\d{4})年(\d{1,2})月', time_name)
            if m:
                year = int(m.group(1))
                month = int(m.group(2))

        if not year or not month or month < 1 or month > 12:
            continue

        # Extract value
        val_str = str(rec.get("value", "")).strip()
        if not val_str or val_str in ("-", "…", "x", "***", ""):
            continue

        try:
            occupancy = float(val_str)
        except ValueError:
            continue

        if occupancy < 0 or occupancy > 100:
            continue

        monthly_data.append({
            "year": year,
            "month": month,
            "occupancy_pct": round(occupancy, 1),
        })

    # Sort chronologically and deduplicate (keep latest value per year-month)
    monthly_data.sort(key=lambda x: (x["year"], x["month"]))
    seen = {}
    for item in monthly_data:
        key = (item["year"], item["month"])
        seen[key] = item

    return sorted(seen.values(), key=lambda x: (x["year"], x["month"]))


def extract_guest_nights(records):
    """Extract total guest-night records for Kyoto Prefecture."""
    monthly_data = []

    for rec in records:
        is_guest_nights = False
        for key, value in rec.items():
            if "_name" in key and "延べ宿泊者数" in str(value):
                is_guest_nights = True
                break

        if not is_guest_nights:
            continue

        # Also filter for "総数" (total) if there are subcategories
        has_total = any(
            "_name" in k and "総数" in str(v)
            for k, v in rec.items()
        )
        # Accept if either it's a total or there's no subcategory distinction
        if not has_total:
            # Check if there are any name fields with specific subcategories
            has_subcategory = any(
                "_name" in k and ("日本人" in str(v) or "外国人" in str(v))
                for k, v in rec.items()
            )
            if has_subcategory:
                continue

        time_code = rec.get("time_code", rec.get("cat02_code", ""))
        time_name = rec.get("time_name", rec.get("cat02_name", ""))

        year = None
        month = None
        if re.match(r'^\d{6}', time_code):
            year = int(time_code[:4])
            month = int(time_code[4:6])
        elif re.match(r'^\d{10}', time_code):
            year = int(time_code[:4])
            month_part = time_code[6:8]
            if month_part.isdigit():
                month = int(month_part)
        if not year or not month:
            m = re.search(r'(\d{4})年(\d{1,2})月', time_name)
            if m:
                year = int(m.group(1))
                month = int(m.group(2))

        if not year or not month:
            continue

        val_str = str(rec.get("value", "")).strip()
        if not val_str or val_str in ("-", "…", "x", "***", ""):
            continue

        try:
            guest_nights = int(float(val_str))
        except ValueError:
            continue

        monthly_data.append({
            "year": year,
            "month": month,
            "guest_nights": guest_nights,
        })

    monthly_data.sort(key=lambda x: (x["year"], x["month"]))
    seen = {}
    for item in monthly_data:
        key = (item["year"], item["month"])
        seen[key] = item
    return sorted(seen.values(), key=lambda x: (x["year"], x["month"]))


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------
def main():
    import argparse

    parser = argparse.ArgumentParser(
        description="Fetch MLIT accommodation occupancy data from e-Stat API"
    )
    parser.add_argument(
        "--months", type=int, default=36,
        help="Number of months to retrieve (default: 36)",
    )
    args = parser.parse_args()

    print("=" * 70)
    print("FETCH MLIT OCCUPANCY DATA (v1.0)")
    print("=" * 70)

    # Check API key
    app_id = os.environ.get("ESTAT_APP_ID")
    if not app_id:
        print("\n  ESTAT_APP_ID environment variable not set.")
        print("  To enable MLIT occupancy data fetching:")
        print("    1. Register at https://www.e-stat.go.jp/api/")
        print("    2. Create an application to get an appId")
        print("    3. Set the environment variable:")
        print('       set ESTAT_APP_ID=your_app_id  (Windows)')
        print('       export ESTAT_APP_ID=your_app_id  (Linux/Mac)')
        print("\n  Skipping MLIT fetch (pipeline will use hardcoded occupancy).")
        print("=" * 70)
        sys.exit(0)

    print(f"  API key: set (ESTAT_APP_ID)")
    print(f"  Target:  Kyoto Prefecture (code {KYOTO_AREA_CODE})")
    print(f"  Survey:  Accommodation Travel Statistics ({STATS_CODE})")

    # Step 1: Find relevant tables
    print("\n  Step 1: Discovering available tables...")
    try:
        tables = estat_get_stats_list(app_id, STATS_CODE)
    except requests.exceptions.RequestException as e:
        print(f"  ERROR: Failed to query e-Stat table list: {e}")
        print("  Check your ESTAT_APP_ID and network connection.")
        print("=" * 70)
        sys.exit(1)

    print(f"  Found {len(tables)} tables for survey {STATS_CODE}")

    # Filter for monthly occupancy tables
    # Look for tables with 客室稼働率 (room occupancy rate) or 都道府県 (prefecture)
    candidate_tables = []
    for table in tables:
        title = table.get("TITLE", "")
        if isinstance(title, dict):
            title = title.get("$", "")

        stat_name = table.get("STAT_NAME", "")
        if isinstance(stat_name, dict):
            stat_name = stat_name.get("$", "")

        table_id = table.get("@id", "")

        # Prefer tables with occupancy rate or monthly data
        relevance = 0
        title_lower = str(title).lower()
        if "客室稼働率" in str(title) or "稼働率" in str(title):
            relevance += 3
        if "都道府県" in str(title):
            relevance += 2
        if "月" in str(title):
            relevance += 1
        if relevance > 0:
            candidate_tables.append((relevance, table_id, title))

    candidate_tables.sort(key=lambda x: -x[0])

    if not candidate_tables:
        # Fall back to trying all tables
        print("  No occupancy-specific tables found. Trying all tables...")
        candidate_tables = [
            (0, t.get("@id", ""), t.get("TITLE", {}).get("$", "") if isinstance(t.get("TITLE"), dict) else t.get("TITLE", ""))
            for t in tables[:10]
        ]

    print(f"  Candidate tables: {len(candidate_tables)}")
    for rel, tid, title in candidate_tables[:5]:
        print(f"    [{rel}] {tid}: {title[:60]}")

    # Step 2: Fetch data from best candidate tables
    print("\n  Step 2: Fetching occupancy data...")
    occupancy_series = []
    guest_nights_series = []
    source_table_id = None

    for _, table_id, title in candidate_tables[:5]:
        print(f"    Trying table {table_id}...")
        time.sleep(0.5)  # Rate limiting

        try:
            response = estat_get_stats_data(
                app_id, table_id, cd_area=KYOTO_AREA_CODE
            )
        except requests.exceptions.RequestException as e:
            print(f"    WARNING: Failed to fetch table {table_id}: {e}")
            continue

        # Check for API errors
        stat_data = response.get("GET_STATS_DATA", {})
        result = stat_data.get("RESULT", {})
        status = result.get("STATUS", "")
        if str(status) != "0":
            error_msg = result.get("ERROR_MSG", "Unknown error")
            print(f"    API status {status}: {error_msg}")
            continue

        records, dim_lookup = parse_estat_response(response)
        print(f"    Records: {len(records)}")

        if not records:
            continue

        # Try to extract occupancy
        occ = extract_occupancy_series(records)
        if occ:
            print(f"    Occupancy data points: {len(occ)}")
            if len(occ) > len(occupancy_series):
                occupancy_series = occ
                source_table_id = table_id

        # Try to extract guest nights
        gn = extract_guest_nights(records)
        if gn:
            print(f"    Guest-night data points: {len(gn)}")
            if len(gn) > len(guest_nights_series):
                guest_nights_series = gn

        # If we have good occupancy data, stop searching
        if len(occupancy_series) >= 12:
            break

    # Step 3: Structure output
    print(f"\n  Step 3: Building output...")
    print(f"    Occupancy records: {len(occupancy_series)}")
    print(f"    Guest-night records: {len(guest_nights_series)}")

    if not occupancy_series:
        print("  WARNING: No occupancy data extracted from e-Stat.")
        print("  The API response structure may have changed.")
        print("  Saving empty result.")

        output = {
            "version": "1.0",
            "source": "MLIT Accommodation Travel Statistics Survey (宿泊旅行統計調査)",
            "area": "Kyoto Prefecture (京都府)",
            "area_code": KYOTO_AREA_CODE,
            "fetched_at": datetime.now().isoformat(timespec="seconds"),
            "status": "no_data",
            "tables_searched": len(candidate_tables),
            "monthly_occupancy": [],
            "guest_nights": [],
            "annual_summary": {},
            "comparison_to_model": {},
        }

        with open(OUTPUT_PATH, "w", encoding="utf-8") as f:
            json.dump(output, f, ensure_ascii=False, indent=2)
        print(f"  Saved to {OUTPUT_PATH}")
        print("=" * 70)
        return

    # Merge guest-nights into occupancy records
    gn_lookup = {(g["year"], g["month"]): g["guest_nights"] for g in guest_nights_series}
    for occ in occupancy_series:
        occ["guest_nights"] = gn_lookup.get((occ["year"], occ["month"]))

    # Compute annual summaries
    annual = {}
    for item in occupancy_series:
        yr = str(item["year"])
        if yr not in annual:
            annual[yr] = {"months": [], "guest_nights_total": 0}
        annual[yr]["months"].append(item["occupancy_pct"])
        if item.get("guest_nights"):
            annual[yr]["guest_nights_total"] += item["guest_nights"]

    annual_summary = {}
    for yr, data in sorted(annual.items()):
        months = data["months"]
        annual_summary[yr] = {
            "mean_occupancy": round(sum(months) / len(months), 1),
            "months_available": len(months),
            "total_guest_nights": data["guest_nights_total"] or None,
        }

    # Compare with model's hardcoded occupancy
    comparison = {}

    # Monthly comparison (averaged across all years in the data)
    month_observed = {}
    for item in occupancy_series:
        m = item["month"]
        month_observed.setdefault(m, []).append(item["occupancy_pct"])

    monthly_deltas = {}
    for m in range(1, 13):
        model_val = MODEL_MONTHLY_OCCUPANCY.get(m)
        observed_vals = month_observed.get(m, [])
        if model_val and observed_vals:
            observed_avg = round(sum(observed_vals) / len(observed_vals), 1)
            monthly_deltas[str(m)] = {
                "model": model_val,
                "observed": observed_avg,
                "delta": round(observed_avg - model_val, 1),
            }

    # Annual comparison
    annual_comparison = {}
    for yr_str, model_val in MODEL_ANNUAL_OCCUPANCY.items():
        yr_key = str(yr_str)
        if yr_key in annual_summary:
            obs_val = annual_summary[yr_key]["mean_occupancy"]
            annual_comparison[yr_key] = {
                "model": model_val,
                "observed": obs_val,
                "delta": round(obs_val - model_val, 1),
            }

    comparison = {
        "monthly_deltas": monthly_deltas,
        "annual_deltas": annual_comparison,
    }

    # Print summary
    print(f"\n  Occupancy time series:")
    for item in occupancy_series[-12:]:
        gn_str = f", {item['guest_nights']:,} nights" if item.get("guest_nights") else ""
        print(f"    {item['year']}-{item['month']:02d}: "
              f"{item['occupancy_pct']}%{gn_str}")

    print(f"\n  Annual summary:")
    for yr, data in sorted(annual_summary.items()):
        gn_str = f", {data['total_guest_nights']:,} nights" if data.get("total_guest_nights") else ""
        print(f"    {yr}: {data['mean_occupancy']}% "
              f"({data['months_available']} months{gn_str})")

    if monthly_deltas:
        print(f"\n  Model comparison (observed - model):")
        for m in range(1, 13):
            m_str = str(m)
            if m_str in monthly_deltas:
                d = monthly_deltas[m_str]
                sign = "+" if d["delta"] >= 0 else ""
                print(f"    Month {m:2d}: model={d['model']}%, "
                      f"observed={d['observed']}%, "
                      f"delta={sign}{d['delta']}%")

    # Save output
    output = {
        "version": "1.0",
        "source": "MLIT Accommodation Travel Statistics Survey (宿泊旅行統計調査)",
        "area": "Kyoto Prefecture (京都府)",
        "area_code": KYOTO_AREA_CODE,
        "source_table_id": source_table_id,
        "fetched_at": datetime.now().isoformat(timespec="seconds"),
        "status": "complete",
        "monthly_occupancy": occupancy_series,
        "guest_nights": guest_nights_series,
        "annual_summary": annual_summary,
        "comparison_to_model": comparison,
    }

    with open(OUTPUT_PATH, "w", encoding="utf-8") as f:
        json.dump(output, f, ensure_ascii=False, indent=2)

    print(f"\n  Saved to {OUTPUT_PATH}")
    print("=" * 70)


if __name__ == "__main__":
    main()
