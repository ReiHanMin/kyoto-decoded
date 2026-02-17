"""
Simulate 4 policy scenarios projecting accommodation growth to 2031.

Scenarios:
A. Baseline — current growth trajectory continues
B. Scenic restriction — zero new permits in scenic + residential zones
C. Stacking cap — max 3 minpaku units per building
D. Tourism corridor — 20% growth boost in station-adjacent wards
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
SIGNALS_PATH = os.path.join(BASE_DIR, "data", "strategic_signals.json")
OUTPUT_PATH = os.path.join(BASE_DIR, "data", "scenario_projections.json")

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

# Station-adjacent wards (for tourism corridor scenario)
STATION_WARDS = ["下京区", "中京区", "伏見区", "南区"]

PROJECTION_YEARS = list(range(2027, 2032))
RECENT_PERIOD = (2023, 2026)  # 4 years for growth rate calculation


def extract_ward(addr):
    match = re.search(r"(北|上京|左京|中京|東山|山科|下京|南|右京|西京|伏見)区", str(addr))
    return match.group(0) if match else ""


def main():
    print("=" * 70)
    print("SCENARIO SIMULATION (2027-2031)")
    print("=" * 70)

    # Load data
    permits = gpd.read_file(PERMITS_PATH)
    minpaku = gpd.read_file(MINPAKU_PATH)
    buildings = gpd.read_file(BUILDINGS_PATH)

    with open(SIGNALS_PATH, "r", encoding="utf-8") as f:
        signals = json.load(f)

    minpaku["ward"] = minpaku["address"].apply(extract_ward)
    buildings["ward"] = buildings["address"].apply(extract_ward)

    print(f"  Permits: {len(permits)}, Minpaku: {len(minpaku)}, Buildings: {len(buildings)}")

    # --- Compute ward-level growth rates from recent period ---
    years_in_period = RECENT_PERIOD[1] - RECENT_PERIOD[0] + 1

    growth_rates = {}
    for ward in WARDS:
        w_permits = permits[permits["ward"] == ward]
        w_minpaku = minpaku[minpaku["ward"] == ward]
        w_buildings = buildings[buildings["ward"] == ward]

        # Recent permit growth
        recent_permits = w_permits[
            (w_permits["permit_year"] >= RECENT_PERIOD[0]) &
            (w_permits["permit_year"] <= RECENT_PERIOD[1])
        ]
        permit_annual = len(recent_permits) / years_in_period

        # Recent minpaku growth
        recent_minpaku = w_minpaku[
            (w_minpaku["year"] >= RECENT_PERIOD[0]) &
            (w_minpaku["year"] <= RECENT_PERIOD[1])
        ]
        minpaku_annual = len(recent_minpaku) / years_in_period

        # Current totals
        current_permits = len(w_permits)
        current_minpaku = len(w_minpaku)
        current_total = current_permits + current_minpaku

        # Friction zone ratio (from signals)
        friction_pct = signals["wards"][ward]["friction"]["all_pct"] / 100

        # Stacking ratio (buildings with 3+ units)
        stacking_3plus = len(w_buildings[w_buildings["units"] >= 3])
        total_buildings = len(w_buildings)
        stacking_ratio = stacking_3plus / max(total_buildings, 1)

        growth_rates[ward] = {
            "permit_annual": permit_annual,
            "minpaku_annual": minpaku_annual,
            "current_total": current_total,
            "current_permits": current_permits,
            "current_minpaku": current_minpaku,
            "friction_pct": friction_pct,
            "stacking_ratio": stacking_ratio,
        }

    print(f"\n  Ward growth rates (recent annual):")
    for ward in WARDS:
        gr = growth_rates[ward]
        print(f"    {ward}: permits={gr['permit_annual']:.1f}/yr, "
              f"minpaku={gr['minpaku_annual']:.1f}/yr, "
              f"current={gr['current_total']}")

    # --- Define and run scenarios ---
    scenarios_def = {
        "baseline": {
            "description": "Current growth trajectory continues",
            "short": "Baseline",
        },
        "scenic_restrict": {
            "description": "No new permits in scenic + residential friction zones",
            "short": "Scenic restrict",
        },
        "stacking_cap": {
            "description": "Maximum 3 minpaku units per building enforced",
            "short": "Stacking cap",
        },
        "tourism_corridor": {
            "description": "20% growth boost in station-adjacent wards",
            "short": "Tourism corridor",
        },
    }

    scenarios = {}

    for sc_name, sc_def in scenarios_def.items():
        projections = {}

        for ward in WARDS:
            gr = growth_rates[ward]
            yearly = []
            cumulative = gr["current_total"]

            for year in PROJECTION_YEARS:
                new_permits = gr["permit_annual"]
                new_minpaku = gr["minpaku_annual"]

                if sc_name == "scenic_restrict":
                    # Reduce growth by the friction zone proportion
                    new_permits *= (1 - gr["friction_pct"])
                    new_minpaku *= (1 - gr["friction_pct"])

                elif sc_name == "stacking_cap":
                    # Reduce minpaku by stacking ratio (approximation)
                    new_minpaku *= (1 - gr["stacking_ratio"] * 0.5)

                elif sc_name == "tourism_corridor":
                    if ward in STATION_WARDS:
                        new_permits *= 1.2
                        new_minpaku *= 1.2

                new_total = new_permits + new_minpaku
                cumulative += new_total

                yearly.append({
                    "year": year,
                    "new_permits": round(new_permits, 1),
                    "new_minpaku": round(new_minpaku, 1),
                    "new_total": round(new_total, 1),
                    "cumulative": round(cumulative),
                })

            change_pct = round(100 * (cumulative - gr["current_total"]) / max(gr["current_total"], 1), 1)

            projections[ward] = {
                "name_en": WARD_EN[ward],
                "baseline_total": gr["current_total"],
                "projected_2031": round(cumulative),
                "change_pct": change_pct,
                "yearly": yearly,
            }

        # City-wide aggregation
        city_2031 = sum(p["projected_2031"] for p in projections.values())
        city_baseline = sum(p["baseline_total"] for p in projections.values())
        city_change = round(100 * (city_2031 - city_baseline) / max(city_baseline, 1), 1)

        scenarios[sc_name] = {
            "description": sc_def["description"],
            "short": sc_def["short"],
            "city_2031_total": city_2031,
            "city_baseline": city_baseline,
            "city_change_pct": city_change,
            "wards": projections,
        }

    # --- Compute friction zone impact ---
    # For each scenario, estimate what % of new facilities would be in friction zones
    friction_impact = {}
    for sc_name in scenarios:
        if sc_name == "scenic_restrict":
            # By definition, zero new facilities in friction zones
            friction_impact[sc_name] = 0.0
        elif sc_name == "baseline":
            # Friction stays at current city-wide rate
            friction_impact[sc_name] = round(signals["city_totals"]["friction_pct"], 1)
        elif sc_name == "stacking_cap":
            # Slight reduction (stacking tends to be in non-friction areas)
            friction_impact[sc_name] = round(signals["city_totals"]["friction_pct"] * 0.95, 1)
        else:
            # Tourism corridor: station wards tend to be commercial, lower friction
            friction_impact[sc_name] = round(signals["city_totals"]["friction_pct"] * 0.9, 1)

    # --- Print summary ---
    print(f"\n  Scenario comparison (2031):")
    print(f"  {'Scenario':<22} {'2026':>7} {'2031':>7} {'Change':>8} {'Friction%':>10}")
    print(f"  {'-'*22} {'-'*7} {'-'*7} {'-'*8} {'-'*10}")
    for sc_name, sc in scenarios.items():
        print(f"  {sc['short']:<22} {sc['city_baseline']:>7} {sc['city_2031_total']:>7} "
              f"{sc['city_change_pct']:>+7.1f}% {friction_impact[sc_name]:>9.1f}%")

    print(f"\n  Most affected wards per scenario:")
    for sc_name, sc in scenarios.items():
        # Find ward with largest absolute change vs baseline scenario
        most_growth = max(sc["wards"].items(), key=lambda x: x[1]["change_pct"])
        print(f"    {sc['short']}: {most_growth[0]} ({most_growth[1]['name_en']}) "
              f"+{most_growth[1]['change_pct']}%")

    # --- Save ---
    output = {
        "projection_range": "2027-2031",
        "base_year": 2026,
        "scenarios": scenarios,
        "comparison": {
            "totals_2031": {sc: scenarios[sc]["city_2031_total"] for sc in scenarios},
            "change_pct": {sc: scenarios[sc]["city_change_pct"] for sc in scenarios},
            "friction_pct": friction_impact,
        },
    }

    with open(OUTPUT_PATH, "w", encoding="utf-8") as f:
        json.dump(output, f, ensure_ascii=False, indent=2)

    print(f"\n  Saved to {OUTPUT_PATH}")
    print("=" * 70)


if __name__ == "__main__":
    main()
