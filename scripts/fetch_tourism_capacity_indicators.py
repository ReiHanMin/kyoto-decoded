"""
Build tourism capacity indicator time series aligned to monthly periods.

Inputs (best effort):
  - data/mlit_occupancy.json
  - data/rakuten_prices.json
  - data/demand_model.json
  - data/hotels_enriched.geojson

Output:
  data/tourism_capacity_timeseries.json

Produces:
  - occupancy, ADR proxy, visitor proxy, facility count
  - demand_signal = weighted_index(occupancy, ADR trend, visitor growth)
"""

import json
import os
import statistics
import sys
from datetime import datetime

sys.stdout.reconfigure(encoding="utf-8", line_buffering=True)

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA_DIR = os.path.join(BASE_DIR, "data")
OUTPUT_PATH = os.path.join(DATA_DIR, "tourism_capacity_timeseries.json")


def load_json(path):
    if not os.path.isfile(path):
        return None
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except (OSError, json.JSONDecodeError):
        return None


def load_facility_count():
    p = os.path.join(DATA_DIR, "hotels_enriched.geojson")
    gj = load_json(p)
    if not gj or "features" not in gj:
        return None
    return len(gj.get("features", []))


def occupancy_series():
    mlit = load_json(os.path.join(DATA_DIR, "mlit_occupancy.json"))
    if not mlit:
        return {}
    out = {}
    for r in mlit.get("monthly_occupancy", []):
        y = r.get("year")
        m = r.get("month")
        occ = r.get("occupancy_pct")
        if y and m and occ is not None:
            out[f"{int(y):04d}-{int(m):02d}"] = float(occ)
    return out


def adr_series_from_rakuten():
    rp = load_json(os.path.join(DATA_DIR, "rakuten_prices.json"))
    if not rp:
        return {}

    # Flexible parsing: supports either list or dict structures.
    rows = []
    if isinstance(rp, list):
        rows = rp
    elif isinstance(rp, dict):
        rows = rp.get("records", []) or rp.get("prices", []) or []

    monthly = {}
    for r in rows:
        period = r.get("period") or r.get("month")
        price = r.get("price") or r.get("avg_price") or r.get("adr")
        if period and price is not None:
            key = str(period)[:7]
            try:
                monthly.setdefault(key, []).append(float(price))
            except (TypeError, ValueError):
                continue

    out = {}
    for k, vals in monthly.items():
        if vals:
            out[k] = round(float(statistics.mean(vals)), 2)
    return out


def visitor_series_from_demand():
    dm = load_json(os.path.join(DATA_DIR, "demand_model.json"))
    if not dm:
        return {}
    out = {}
    for r in dm.get("monthly_trend", []):
        key = r.get("period")
        visitors_m = r.get("visitors_m")
        if key and visitors_m is not None:
            out[str(key)[:7]] = float(visitors_m)
    return out


def growth(curr, prev):
    if prev is None or prev == 0:
        return 0.0
    return (curr - prev) / abs(prev)


def clamp01(v):
    return max(0.0, min(1.0, v))


def main():
    print("=" * 70)
    print("FETCH TOURISM CAPACITY INDICATORS (v1.0)")
    print("=" * 70)

    occ = occupancy_series()
    adr = adr_series_from_rakuten()
    visitors = visitor_series_from_demand()
    facility_count = load_facility_count()

    periods = sorted(set(occ.keys()) | set(adr.keys()) | set(visitors.keys()))
    if not periods:
        periods = []

    series = []
    prev_adr = None
    prev_visitors = None

    for p in periods:
        occ_v = occ.get(p)
        adr_v = adr.get(p)
        vis_v = visitors.get(p)

        adr_tr = growth(adr_v, prev_adr) if adr_v is not None else 0.0
        vis_gr = growth(vis_v, prev_visitors) if vis_v is not None else 0.0

        occ_score = clamp01((occ_v or 0.0) / 100.0)
        adr_score = clamp01(0.5 + adr_tr)
        vis_score = clamp01(0.5 + vis_gr)
        demand_signal = round(
            0.45 * occ_score + 0.30 * adr_score + 0.25 * vis_score,
            4,
        )

        series.append(
            {
                "period": p,
                "occupancy_pct": None if occ_v is None else round(occ_v, 2),
                "adr_proxy_jpy": None if adr_v is None else round(adr_v, 2),
                "visitor_proxy_m": None if vis_v is None else round(vis_v, 4),
                "facility_count": facility_count,
                "adr_trend_mom": round(adr_tr, 4),
                "visitor_growth_mom": round(vis_gr, 4),
                "demand_signal": demand_signal,
                "confidence": (
                    "high"
                    if occ_v is not None and adr_v is not None and vis_v is not None
                    else "medium"
                    if occ_v is not None and (adr_v is not None or vis_v is not None)
                    else "low"
                ),
            }
        )

        if adr_v is not None:
            prev_adr = adr_v
        if vis_v is not None:
            prev_visitors = vis_v

    output = {
        "version": "1.0",
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "methodology": {
            "demand_signal_formula": "0.45*occupancy_score + 0.30*adr_trend_score + 0.25*visitor_growth_score",
            "occupancy_score": "occupancy_pct / 100",
            "adr_trend_score": "clamp(0,1,0.5 + mom_change)",
            "visitor_growth_score": "clamp(0,1,0.5 + mom_growth)",
        },
        "source_notes": [
            "Kyoto City Tourism indicators are approximated through available local feeds when direct API/source is unavailable.",
            "Demand signal is intentionally conservative to avoid overfitting.",
            "Confidence is marked per period based on field completeness.",
        ],
        "series": series,
    }

    with open(OUTPUT_PATH, "w", encoding="utf-8") as f:
        json.dump(output, f, ensure_ascii=False, indent=2)

    print(f"  Periods: {len(series)}")
    print(f"  Output:  {OUTPUT_PATH}")
    print("=" * 70)


if __name__ == "__main__":
    main()
