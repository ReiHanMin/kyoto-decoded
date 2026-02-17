"""
Build construction pipeline index for Kyoto accommodation-related supply.

Input:
  - data/mlit_building_starts_raw.json
  - data/tourism_capacity_timeseries.json (optional, used for context)

Output:
  - data/construction_pipeline_index.json

Core metric:
  construction_pipeline_index = weighted moving average of
  accommodation floor-area starts.
"""

import json
import os
import sys
from datetime import datetime

sys.stdout.reconfigure(encoding="utf-8", line_buffering=True)

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA_DIR = os.path.join(BASE_DIR, "data")
MLIT_PATH = os.path.join(DATA_DIR, "mlit_building_starts_raw.json")
TOURISM_PATH = os.path.join(DATA_DIR, "tourism_capacity_timeseries.json")
OUTPUT_PATH = os.path.join(DATA_DIR, "construction_pipeline_index.json")


def load_json(path):
    if not os.path.isfile(path):
        return None
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except (OSError, json.JSONDecodeError):
        return None


def weighted_ma(values, weights):
    if not values:
        return 0.0
    acc = 0.0
    wsum = 0.0
    for v, w in zip(values, weights):
        acc += v * w
        wsum += w
    return acc / max(wsum, 1e-9)


def normalize(v, lo, hi):
    if hi <= lo:
        return 0.0
    return max(0.0, min(1.0, (v - lo) / (hi - lo)))


def main():
    print("=" * 70)
    print("BUILD CONSTRUCTION PIPELINE INDEX (v1.0)")
    print("=" * 70)

    mlit = load_json(MLIT_PATH) or {}
    tourism = load_json(TOURISM_PATH) or {}

    monthly = mlit.get("monthly_aggregates", [])
    monthly = sorted(monthly, key=lambda r: r.get("period", ""))

    if not monthly:
        out = {
            "version": "1.0",
            "generated_at": datetime.now().isoformat(timespec="seconds"),
            "status": "no_data",
            "construction_pipeline_index": [],
            "notes": [
                "No MLIT monthly aggregates available.",
                "Run fetch_mlit_building_starts.py first.",
            ],
        }
        with open(OUTPUT_PATH, "w", encoding="utf-8") as f:
            json.dump(out, f, ensure_ascii=False, indent=2)
        print(f"  No data. Output: {OUTPUT_PATH}")
        print("=" * 70)
        return

    acc_vals = [float(r.get("accommodation_related_m2", 0.0) or 0.0) for r in monthly]
    lo, hi = min(acc_vals), max(acc_vals)
    weights = [0.40, 0.25, 0.18, 0.10, 0.07]  # 5-month weighted MA

    series = []
    for i, row in enumerate(monthly):
        tail = acc_vals[max(0, i - 4) : i + 1]
        w = weights[-len(tail) :]
        wma_m2 = weighted_ma(tail, w)
        idx = round(100 * normalize(wma_m2, lo, hi), 2) if hi > lo else 50.0
        series.append(
            {
                "period": row.get("period"),
                "accommodation_related_m2": round(acc_vals[i], 2),
                "wma_accommodation_m2": round(wma_m2, 2),
                "construction_pipeline_index": idx,
                "record_count": int(row.get("record_count", 0) or 0),
            }
        )

    latest = series[-1]
    tourism_series = tourism.get("series", [])
    tourism_lookup = {r.get("period"): r for r in tourism_series}
    latest_demand = tourism_lookup.get(latest["period"], {}).get("demand_signal")

    output = {
        "version": "1.0",
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "status": "complete",
        "methodology": {
            "index_formula": "normalized weighted moving average of accommodation floor-area starts",
            "weights_recent_to_oldest": weights,
            "normalization": "min-max over available history",
        },
        "source_quality": {
            "mlit_source_mode": mlit.get("source_mode", "unknown"),
            "mlit_uncertainty": mlit.get("uncertainty", "unknown"),
        },
        "construction_pipeline_index": series,
        "latest_summary": {
            "period": latest["period"],
            "index": latest["construction_pipeline_index"],
            "accommodation_related_m2": latest["accommodation_related_m2"],
            "demand_signal_same_period": latest_demand,
        },
    }

    with open(OUTPUT_PATH, "w", encoding="utf-8") as f:
        json.dump(output, f, ensure_ascii=False, indent=2)

    print(f"  Periods: {len(series)}")
    print(f"  Latest index ({latest['period']}): {latest['construction_pipeline_index']}")
    print(f"  Output: {OUTPUT_PATH}")
    print("=" * 70)


if __name__ == "__main__":
    main()
