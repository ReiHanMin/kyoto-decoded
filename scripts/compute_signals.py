"""
Compute ward-level strategic signals from all accommodation datasets.

Five indices per ward:
1. Saturation — total facilities, breakdown by type, city share %
2. Friction pressure — % of facilities in residential + scenic zones
3. Growth trajectory — ratio of 2023-2026 permits vs 2018-2019 permits
4. Kani shukusho dominance — simple_lodging / total permits
5. Stacking intensity — avg minpaku units per building
"""

import json
import os
import re
import sys
import geopandas as gpd
import numpy as np

sys.stdout.reconfigure(encoding="utf-8", line_buffering=True)

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PERMITS_PATH = os.path.join(BASE_DIR, "data", "hotel_permits_enriched.geojson")
MINPAKU_PATH = os.path.join(BASE_DIR, "data", "minpaku_enriched.geojson")
BUILDINGS_PATH = os.path.join(BASE_DIR, "data", "minpaku_buildings.geojson")
HOTELS_PATH = os.path.join(BASE_DIR, "data", "hotels_enriched.geojson")
OUTPUT_PATH = os.path.join(BASE_DIR, "data", "strategic_signals.json")

WARDS = [
    "上京区", "下京区", "中京区", "伏見区", "北区",
    "南区", "右京区", "山科区", "左京区", "東山区", "西京区",
]

WARD_EN = {
    "上京区": "Kamigyo", "下京区": "Shimogyo", "中京区": "Nakagyo",
    "伏見区": "Fushimi", "北区": "Kita", "南区": "Minami",
    "右京区": "Ukyo", "山科区": "Yamashina", "左京区": "Sakyo",
    "東山区": "Higashiyama", "西京区": "Nishikyo",
}


def extract_ward(addr):
    """Extract ward from a full Kyoto address."""
    match = re.search(r"(北|上京|左京|中京|東山|山科|下京|南|右京|西京|伏見)区", str(addr))
    return match.group(0) if match else ""


def pct(count, total):
    return round(100 * count / total, 1) if total > 0 else 0.0


def main():
    print("=" * 70)
    print("COMPUTE STRATEGIC SIGNALS")
    print("=" * 70)

    # Load all datasets
    permits = gpd.read_file(PERMITS_PATH)
    minpaku = gpd.read_file(MINPAKU_PATH)
    buildings = gpd.read_file(BUILDINGS_PATH)
    hotels = gpd.read_file(HOTELS_PATH)

    print(f"  Permits: {len(permits)}")
    print(f"  Minpaku units: {len(minpaku)}")
    print(f"  Minpaku buildings: {len(buildings)}")
    print(f"  OSM hotels: {len(hotels)}")

    # Extract ward from minpaku addresses
    minpaku["ward"] = minpaku["address"].apply(extract_ward)
    buildings["ward"] = buildings["address"].apply(extract_ward)

    # Permit subtypes
    hotel_ryokan = permits[permits["type_en"] == "hotel_ryokan"]
    simple_lodging = permits[permits["type_en"] == "simple_lodging"]

    # --- City-wide totals ---
    city_total_facilities = len(permits) + len(minpaku)
    city_permits_1819 = len(permits[(permits["permit_year"] >= 2018) & (permits["permit_year"] <= 2019)])
    city_permits_23plus = len(permits[permits["permit_year"] >= 2023])

    city_totals = {
        "total_facilities": city_total_facilities,
        "permits": len(permits),
        "hotel_ryokan": len(hotel_ryokan),
        "simple_lodging": len(simple_lodging),
        "minpaku_units": len(minpaku),
        "minpaku_buildings": len(buildings),
        "osm_hotels": len(hotels),
        "friction_pct": pct(
            int(((permits["zone_class"] == "residential") & (permits["in_scenic"] == True)).sum()) +
            int(((minpaku["zone_class"] == "residential") & (minpaku["in_scenic"] == True)).sum()),
            city_total_facilities
        ),
        "growth_ratio": round(city_permits_23plus / city_permits_1819, 2) if city_permits_1819 > 0 else 0,
        "kani_dominance_pct": pct(len(simple_lodging), len(permits)),
    }

    print(f"\n  City totals: {city_total_facilities} facilities")
    print(f"  Growth ratio (2023+/2018-19): {city_totals['growth_ratio']}")
    print(f"  Kani dominance: {city_totals['kani_dominance_pct']}%")

    # --- Per-ward signals ---
    ward_signals = {}

    for ward in WARDS:
        # Subset each dataset
        w_permits = permits[permits["ward"] == ward]
        w_hr = hotel_ryokan[hotel_ryokan["ward"] == ward]
        w_sl = simple_lodging[simple_lodging["ward"] == ward]
        w_minpaku = minpaku[minpaku["ward"] == ward]
        w_buildings = buildings[buildings["ward"] == ward]
        w_hotels = hotels[hotels["ward"] == ward] if "ward" in hotels.columns else hotels.iloc[0:0]

        total = len(w_permits) + len(w_minpaku)

        # Index 1: Saturation
        saturation = {
            "total": total,
            "hotel_ryokan": len(w_hr),
            "simple_lodging": len(w_sl),
            "minpaku_units": len(w_minpaku),
            "minpaku_buildings": len(w_buildings),
            "osm_hotels": len(w_hotels),
            "city_share_pct": pct(total, city_total_facilities),
        }

        # Index 2: Friction pressure (residential + scenic)
        permit_friction = int(((w_permits["zone_class"] == "residential") & (w_permits["in_scenic"] == True)).sum()) if len(w_permits) > 0 else 0
        minpaku_friction = int(((w_minpaku["zone_class"] == "residential") & (w_minpaku["in_scenic"] == True)).sum()) if len(w_minpaku) > 0 else 0
        sl_friction = int(((w_sl["zone_class"] == "residential") & (w_sl["in_scenic"] == True)).sum()) if len(w_sl) > 0 else 0

        friction = {
            "all_pct": pct(permit_friction + minpaku_friction, total),
            "simple_lodging_pct": pct(sl_friction, len(w_sl)),
            "minpaku_pct": pct(minpaku_friction, len(w_minpaku)),
            "count": permit_friction + minpaku_friction,
        }

        # Index 3: Growth trajectory
        n_1819 = len(w_permits[(w_permits["permit_year"] >= 2018) & (w_permits["permit_year"] <= 2019)])
        n_23plus = len(w_permits[w_permits["permit_year"] >= 2023])

        if n_1819 > 0:
            growth_ratio = round(n_23plus / n_1819, 2)
        elif n_23plus > 0:
            growth_ratio = 99.0  # sentinel: no baseline
        else:
            growth_ratio = 0.0

        growth = {
            "permits_2018_2019": n_1819,
            "permits_2023_plus": n_23plus,
            "ratio": growth_ratio,
        }

        # Index 4: Kani dominance
        kani_dominance_pct = pct(len(w_sl), len(w_permits)) if len(w_permits) > 0 else 0.0

        # Index 5: Stacking intensity
        if len(w_buildings) > 0:
            stacking_avg = round(float(w_buildings["units"].mean()), 1)
            stacking_3plus = int((w_buildings["units"] >= 3).sum())
            stacking_max = int(w_buildings["units"].max())
        else:
            stacking_avg = 0.0
            stacking_3plus = 0
            stacking_max = 0

        stacking = {
            "avg_units": stacking_avg,
            "buildings_3plus": stacking_3plus,
            "max_units": stacking_max,
        }

        ward_signals[ward] = {
            "name_en": WARD_EN[ward],
            "saturation": saturation,
            "friction": friction,
            "growth": growth,
            "kani_dominance_pct": kani_dominance_pct,
            "stacking": stacking,
        }

    # --- Compute alert levels ---
    # Composite score: normalize each index to 0-1, sum
    sat_vals = [w["saturation"]["total"] for w in ward_signals.values()]
    fri_vals = [w["friction"]["all_pct"] for w in ward_signals.values()]
    gro_vals = [w["growth"]["ratio"] for w in ward_signals.values()]
    kan_vals = [w["kani_dominance_pct"] for w in ward_signals.values()]
    stk_vals = [w["stacking"]["avg_units"] for w in ward_signals.values()]

    def normalize(vals):
        mn, mx = min(vals), max(vals)
        if mx == mn:
            return [0.5] * len(vals)
        return [(v - mn) / (mx - mn) for v in vals]

    sat_n = normalize(sat_vals)
    fri_n = normalize(fri_vals)
    gro_n = normalize([min(v, 2.0) for v in gro_vals])  # cap at 2.0 for normalization
    kan_n = normalize(kan_vals)
    stk_n = normalize(stk_vals)

    composite_scores = []
    for i, ward in enumerate(WARDS):
        score = round(sat_n[i] * 0.3 + fri_n[i] * 0.25 + gro_n[i] * 0.15 + kan_n[i] * 0.15 + stk_n[i] * 0.15, 3)
        composite_scores.append(score)
        ward_signals[ward]["composite_score"] = score

    # Alert levels based on composite score
    scores_sorted = sorted(composite_scores)
    p75 = scores_sorted[int(len(scores_sorted) * 0.75)]
    p50 = scores_sorted[int(len(scores_sorted) * 0.50)]

    for i, ward in enumerate(WARDS):
        score = composite_scores[i]
        if score >= p75:
            alert = "high"
        elif score >= p50:
            alert = "moderate"
        else:
            alert = "low"
        ward_signals[ward]["alert_level"] = alert

    # --- Print summary ---
    print(f"\n{'Ward':<8} {'EN':<14} {'Total':>6} {'Fri%':>6} {'Grow':>6} {'Kani%':>6} {'Stack':>6} {'Score':>6} {'Alert':<8}")
    print(f"{'-'*8} {'-'*14} {'-'*6} {'-'*6} {'-'*6} {'-'*6} {'-'*6} {'-'*6} {'-'*8}")
    for ward in sorted(WARDS, key=lambda w: -ward_signals[w]["composite_score"]):
        w = ward_signals[ward]
        print(f"  {ward:<6} {w['name_en']:<14} {w['saturation']['total']:>6} "
              f"{w['friction']['all_pct']:>5.1f}% {w['growth']['ratio']:>5.2f}x "
              f"{w['kani_dominance_pct']:>5.1f}% {w['stacking']['avg_units']:>5.1f} "
              f"{w['composite_score']:>5.3f} {w['alert_level']:<8}")

    # --- Top 3 highest pressure wards ---
    ranked = sorted(WARDS, key=lambda w: -ward_signals[w]["composite_score"])
    print(f"\n  Top 3 pressure wards:")
    for i, ward in enumerate(ranked[:3]):
        w = ward_signals[ward]
        print(f"    {i+1}. {ward} ({w['name_en']}): score={w['composite_score']:.3f} [{w['alert_level'].upper()}]")

    # --- Save ---
    output = {
        "city_totals": city_totals,
        "wards": ward_signals,
        "ranking": [{"ward": w, "name_en": ward_signals[w]["name_en"],
                      "score": ward_signals[w]["composite_score"],
                      "alert": ward_signals[w]["alert_level"]} for w in ranked],
    }

    with open(OUTPUT_PATH, "w", encoding="utf-8") as f:
        json.dump(output, f, ensure_ascii=False, indent=2)

    print(f"\n  Saved to {OUTPUT_PATH}")
    print("=" * 70)


if __name__ == "__main__":
    main()
