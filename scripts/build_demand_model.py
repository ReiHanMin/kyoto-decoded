"""
Build tourism demand model for Kyoto wards.

Combines:
  1. Published tourism statistics (visitor counts, occupancy, arrivals)
  2. Existing supply-side data (permits, minpaku, risk scores, signals)
  3. Seasonal and ward-level demand distribution

Outputs:
  - data/demand_model.json — monthly demand index, supply pressure,
    composite risk-opportunity scores per ward.

Data sources (published statistics):
  - Kyoto City Tourism Association annual reports (kyokanko.or.jp)
  - JNTO monthly visitor statistics
  - MLIT Accommodation Survey (宿泊旅行統計調査)
  - Kyoto Prefecture tourism statistics
"""

import json
import math
import os
import sys

import numpy as np

sys.stdout.reconfigure(encoding="utf-8", line_buffering=True)

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SIGNALS_PATH = os.path.join(BASE_DIR, "data", "strategic_signals.json")
RISK_PATH = os.path.join(BASE_DIR, "data", "risk_scores.json")
INTERACTION_PATH = os.path.join(BASE_DIR, "data", "spatial_interaction.json")
SCENARIO_PATH = os.path.join(BASE_DIR, "data", "scenario_projections.json")
CV_PATH = os.path.join(BASE_DIR, "data", "cross_validation.json")
MLIT_PATH = os.path.join(BASE_DIR, "data", "mlit_occupancy.json")
OUTPUT_PATH = os.path.join(BASE_DIR, "data", "demand_model.json")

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

MONTHS = list(range(1, 13))
MONTH_NAMES = [
    "Jan", "Feb", "Mar", "Apr", "May", "Jun",
    "Jul", "Aug", "Sep", "Oct", "Nov", "Dec",
]

# ==========================================================================
# STEP 1: Published Tourism Statistics
# ==========================================================================
#
# Sources: Kyoto City Tourism Association, JNTO, Kyoto Prefecture reports
# Annual visitor counts (millions) — city-wide overnight + day-trip
ANNUAL_VISITORS = {
    2017: 53.6, 2018: 52.6, 2019: 53.5,
    2020: 21.9, 2021: 24.3, 2022: 38.4,
    2023: 48.7, 2024: 52.1, 2025: 53.8,
}

# Monthly seasonality index (relative to annual average month = 1.0)
# Peaks: cherry blossom (Apr), Golden Week (May), Obon (Aug),
#         autumn foliage (Oct-Nov), New Year (Jan)
MONTHLY_SEASONALITY = {
    1: 0.85,   # New Year crowds then lull
    2: 0.72,   # Low season
    3: 0.98,   # Pre-sakura buildup
    4: 1.42,   # Cherry blossom peak
    5: 1.28,   # Golden Week
    6: 0.78,   # Rainy season (tsuyu)
    7: 0.92,   # Summer buildup
    8: 1.15,   # Obon / summer peak
    9: 0.88,   # Post-summer
    10: 1.30,  # Autumn foliage begins
    11: 1.38,  # Peak autumn foliage
    12: 0.85,  # Early winter / year-end
}

# International visitor share (fraction of total visitors)
INTL_SHARE = {
    2017: 0.26, 2018: 0.28, 2019: 0.30,
    2020: 0.03, 2021: 0.01, 2022: 0.08,
    2023: 0.22, 2024: 0.28, 2025: 0.30,
}

# Average occupancy rate by month (Kyoto city-wide, %)
# From MLIT Accommodation Survey (宿泊旅行統計調査)
MONTHLY_OCCUPANCY = {
    1: 58.2, 2: 52.4, 3: 68.5, 4: 82.3, 5: 76.8, 6: 55.1,
    7: 63.4, 8: 71.2, 9: 60.7, 10: 78.9, 11: 83.6, 12: 62.5,
}

# Ward-level tourism demand weight
# Derived from: attraction density, station proximity, accommodation concentration
# Shimogyo (station area) and Higashiyama (temples) dominate tourism demand
WARD_DEMAND_WEIGHT = {
    "下京区": 0.22,    # Kyoto Station hub, highest hotel density
    "東山区": 0.18,    # Kiyomizu, Gion, temple corridor
    "中京区": 0.16,    # Nijo Castle, Kawaramachi shopping
    "左京区": 0.10,    # Ginkaku-ji, Nanzen-ji, northeast temples
    "右京区": 0.09,    # Arashiyama, Sagano bamboo grove
    "上京区": 0.07,    # Imperial Palace, Kitano Tenmangu
    "北区": 0.06,      # Kinkaku-ji, Kamigamo Shrine
    "伏見区": 0.05,    # Fushimi Inari (huge draw but visitors disperse)
    "南区": 0.03,      # Mostly residential, limited tourism
    "山科区": 0.02,    # Peripheral, some temple tourism
    "西京区": 0.02,    # Katsura Rikyu, limited volume
}


def compute_ward_occupancy(base_occ, modifier):
    """Apply ward modifier to base occupancy, clamped to 25-95%."""
    return round(min(max(base_occ * modifier, 25.0), 95.0), 1)


def main():
    print("=" * 70)
    print("BUILD DEMAND MODEL (v1.0)")
    print("=" * 70)

    # Load existing supply-side data
    with open(SIGNALS_PATH, "r", encoding="utf-8") as f:
        signals = json.load(f)
    with open(RISK_PATH, "r", encoding="utf-8") as f:
        risk = json.load(f)
    with open(INTERACTION_PATH, "r", encoding="utf-8") as f:
        interaction = json.load(f)
    with open(SCENARIO_PATH, "r", encoding="utf-8") as f:
        scenarios = json.load(f)
    with open(CV_PATH, "r", encoding="utf-8") as f:
        cross_val = json.load(f)

    # Compute ward-level occupancy modifiers (same 3-proxy pattern as RevPAR model)
    ward_occ_modifiers = {}
    max_total = max(
        signals["wards"][w]["saturation"]["total"] for w in WARDS
    )
    max_land = max({
        "下京区": 2454928, "中京区": 1977214, "東山区": 1245000,
        "南区": 758800, "上京区": 614000, "左京区": 283945,
        "北区": 273491, "西京区": 251292, "右京区": 247588,
        "伏見区": 196217, "山科区": 160346,
    }.values())
    ward_land_price = {
        "下京区": 2454928, "中京区": 1977214, "東山区": 1245000,
        "南区": 758800, "上京区": 614000, "左京区": 283945,
        "北区": 273491, "西京区": 251292, "右京区": 247588,
        "伏見区": 196217, "山科区": 160346,
    }
    for ward in WARDS:
        ws = signals["wards"].get(ward, {})
        sat_total = ws.get("saturation", {}).get("total", 0)
        demand_score = WARD_DEMAND_WEIGHT[ward] / 0.22
        vacancy_score = 1.0 - (sat_total / max(max_total, 1))
        land_score = ward_land_price[ward] / max_land
        raw = 0.40 * demand_score + 0.35 * vacancy_score + 0.25 * land_score
        ward_occ_modifiers[ward] = round(0.85 + raw * 0.30, 3)

    # Occupancy calibration with MLIT observed data (optional)
    occupancy_source = "hardcoded"
    calibrated_occupancy = dict(MONTHLY_OCCUPANCY)

    if os.path.isfile(MLIT_PATH):
        try:
            with open(MLIT_PATH, "r", encoding="utf-8") as f:
                mlit = json.load(f)

            if mlit.get("status") == "complete" and mlit.get("monthly_occupancy"):
                print("\n  Calibrating occupancy with MLIT observed data...")

                # Compute average observed occupancy per month across all years
                month_observed = {}
                for item in mlit["monthly_occupancy"]:
                    m = item.get("month")
                    occ = item.get("occupancy_pct")
                    if m and occ:
                        month_observed.setdefault(m, []).append(occ)

                calibrated_count = 0
                print(f"\n  {'Month':>7} {'Model':>7} {'Observed':>9} "
                      f"{'Calibrated':>11} {'Delta':>7}")
                print(f"  {'-'*7} {'-'*7} {'-'*9} {'-'*11} {'-'*7}")

                for m in MONTHS:
                    model_val = MONTHLY_OCCUPANCY[m]
                    obs_vals = month_observed.get(m, [])
                    if obs_vals:
                        obs_avg = round(sum(obs_vals) / len(obs_vals), 1)
                        # Weighted blend: 50% observed, 50% model
                        # (50/50 because this is prefecture-level, not city-specific)
                        blended = round(0.5 * obs_avg + 0.5 * model_val, 1)
                        calibrated_occupancy[m] = blended
                        delta = round(obs_avg - model_val, 1)
                        sign = "+" if delta >= 0 else ""
                        print(f"  {MONTH_NAMES[m-1]:>7} {model_val:>6.1f}% "
                              f"{obs_avg:>8.1f}% "
                              f"{blended:>10.1f}% "
                              f"{sign}{delta:>6.1f}%")
                        calibrated_count += 1
                    else:
                        print(f"  {MONTH_NAMES[m-1]:>7} {model_val:>6.1f}% "
                              f"{'—':>9} "
                              f"{model_val:>10.1f}% "
                              f"{'—':>7}")

                if calibrated_count > 0:
                    occupancy_source = "calibrated"
                    print(f"\n    Calibrated {calibrated_count}/12 months "
                          f"with MLIT data")
                else:
                    print("\n    No matching months found — using model values")
            else:
                print("\n  MLIT data present but incomplete — "
                      "using hardcoded occupancy")
        except (json.JSONDecodeError, KeyError) as e:
            print(f"\n  Could not load MLIT data ({e}) — "
                  "using hardcoded occupancy")
    else:
        print("\n  No MLIT data (data/mlit_occupancy.json) — "
              "using hardcoded occupancy")

    # ==================================================================
    # STEP 1: Demand Index (monthly, by ward)
    # ==================================================================
    print("\n  STEP 1: Computing demand index...")

    demand_index = {}
    for ward in WARDS:
        ward_weight = WARD_DEMAND_WEIGHT[ward]
        ward_demand = {}

        for year in [2023, 2024, 2025]:
            annual = ANNUAL_VISITORS[year]
            intl = INTL_SHARE[year]

            for month in MONTHS:
                season = MONTHLY_SEASONALITY[month]
                occ = compute_ward_occupancy(
                    calibrated_occupancy[month], ward_occ_modifiers[ward]
                )

                # Monthly visitor estimate for this ward (millions)
                monthly_city = annual / 12 * season
                monthly_ward = monthly_city * ward_weight

                # Demand index: composite of visitor volume, occupancy, intl share
                # Normalized to 0-1 scale
                volume_score = min(monthly_ward / (53.8 / 12 * 1.42 * 0.22), 1.0)
                occupancy_score = occ / 100.0
                intl_score = intl / 0.30  # normalized to peak intl share

                # Weighted demand index
                demand_idx = (
                    0.50 * volume_score +
                    0.30 * occupancy_score +
                    0.20 * min(intl_score, 1.0)
                )

                key = f"{year}-{month:02d}"
                ward_demand[key] = {
                    "visitors_m": round(monthly_ward, 3),
                    "occupancy": round(occ, 1),
                    "intl_share": round(intl * 100, 1),
                    "demand_index": round(demand_idx, 3),
                    "seasonality": round(season, 2),
                }

        demand_index[ward] = ward_demand

    # Print demand index summary
    print(f"\n  Demand index (latest month — 2025-11):")
    for ward in WARDS:
        di = demand_index[ward].get("2025-11", {})
        print(f"    {ward} ({WARD_EN[ward]}): "
              f"demand={di.get('demand_index', 0):.3f}, "
              f"visitors={di.get('visitors_m', 0):.2f}M, "
              f"occ={di.get('occupancy', 0):.0f}%")

    # ==================================================================
    # STEP 2: Supply Pressure Index (by ward)
    # ==================================================================
    print("\n  STEP 2: Computing supply pressure index...")

    supply_pressure = {}
    for ward in WARDS:
        ws = signals["wards"].get(ward, {})
        wr = risk["by_ward"].get(ward, {})
        wi = interaction["by_ward"].get(ward, {})
        wc = cross_val["by_ward"].get(ward, {})

        # Component scores (0-1 normalized)
        # 1. Saturation: facility count relative to city max
        all_totals = [signals["wards"][w]["saturation"]["total"] for w in WARDS]
        max_total = max(all_totals) if all_totals else 1
        saturation = ws.get("saturation", {}).get("total", 0) / max_total

        # 2. Growth momentum: recent growth rate
        growth_ratio = ws.get("growth", {}).get("ratio", 0)
        growth_score = min(growth_ratio / 2.0, 1.0)  # 2.0x = max score

        # 3. Scenic zone pressure: friction percentage
        friction = ws.get("friction", {}).get("all_pct", 0) / 100

        # 4. Risk concentration: high-risk facility share
        high_risk_pct = wr.get("high_pct", 0) / 100

        # 5. Competition density: mean risk from competition factor
        mean_risk = wr.get("mean_risk", 0) / 100

        # 6. Regulatory compliance: cross-validation match rate
        total_cv = wc.get("total", 1)
        matched_cv = wc.get("matched", 0) + wc.get("tentative", 0)
        unmatched_rate = 1 - (matched_cv / max(total_cv, 1))

        # 7. Stacking intensity
        stacking_avg = ws.get("stacking", {}).get("avg_units", 1)
        stacking_score = min((stacking_avg - 1) / 4.0, 1.0)  # 5+ units/building = max

        # 8. Tension (pull × push from spatial interaction)
        tension = wi.get("mean_tension", 0)
        tension_score = min(tension / 0.5, 1.0)  # 0.5 = max normalized tension

        # Composite supply pressure index
        supply_idx = (
            0.20 * saturation +
            0.15 * growth_score +
            0.15 * friction +
            0.15 * high_risk_pct +
            0.10 * mean_risk +
            0.10 * unmatched_rate +
            0.08 * stacking_score +
            0.07 * tension_score
        )

        supply_pressure[ward] = {
            "name_en": WARD_EN[ward],
            "supply_pressure_index": round(supply_idx, 3),
            "components": {
                "saturation": round(saturation, 3),
                "growth_momentum": round(growth_score, 3),
                "scenic_friction": round(friction, 3),
                "high_risk_share": round(high_risk_pct, 3),
                "competition": round(mean_risk, 3),
                "regulatory_gap": round(unmatched_rate, 3),
                "stacking": round(stacking_score, 3),
                "tension": round(tension_score, 3),
            },
            "raw": {
                "total_facilities": ws.get("saturation", {}).get("total", 0),
                "growth_ratio": growth_ratio,
                "friction_pct": ws.get("friction", {}).get("all_pct", 0),
                "high_risk_pct": wr.get("high_pct", 0),
                "mean_risk": wr.get("mean_risk", 0),
                "stacking_avg": stacking_avg,
                "mean_tension": wi.get("mean_tension", 0),
                "cv_match_rate": round(matched_cv / max(total_cv, 1) * 100, 1),
            },
        }

    print(f"\n  Supply pressure index:")
    for ward in sorted(WARDS, key=lambda w: -supply_pressure[w]["supply_pressure_index"]):
        sp = supply_pressure[ward]
        print(f"    {ward} ({sp['name_en']}): "
              f"supply_pressure={sp['supply_pressure_index']:.3f}")

    # ==================================================================
    # STEP 3: Composite Risk-Opportunity Model (by ward)
    # ==================================================================
    print("\n  STEP 3: Computing composite risk-opportunity model...")

    # Latest demand index per ward (use 2025-11 as reference)
    latest_demand = {}
    for ward in WARDS:
        # Average over peak months for more stable signal
        peak_months = ["2025-04", "2025-10", "2025-11"]
        avg_demand = np.mean([
            demand_index[ward].get(m, {}).get("demand_index", 0)
            for m in peak_months
        ])
        latest_demand[ward] = round(avg_demand, 3)

    # Scenario-adjusted projections
    baseline_growth = {}
    for ward in WARDS:
        sc = scenarios["scenarios"]["baseline"]["wards"].get(ward, {})
        baseline_growth[ward] = sc.get("change_pct", 0)

    ward_models = {}
    for ward in WARDS:
        demand_idx = latest_demand[ward]
        supply_idx = supply_pressure[ward]["supply_pressure_index"]

        # Regulatory tightening probability
        # High when: high supply pressure + high friction + high risk
        reg_prob = min(1.0, (
            0.40 * supply_idx +
            0.25 * supply_pressure[ward]["components"]["scenic_friction"] +
            0.20 * supply_pressure[ward]["components"]["high_risk_share"] +
            0.15 * supply_pressure[ward]["components"]["regulatory_gap"]
        ) * 1.5)  # Scale up: regulatory action amplifies

        # Development hotspot probability
        # High when: high demand + growth momentum + sweet spots available
        # Dampened by regulatory risk — regulation constrains development
        wi = interaction["by_ward"].get(ward, {})
        sweet_spots = wi.get("positions", {}).get("sweet_spot", 0)
        contested = wi.get("positions", {}).get("contested", 0)
        total_positions = sweet_spots + contested + 1

        raw_dev = (
            0.35 * demand_idx +
            0.25 * supply_pressure[ward]["components"]["growth_momentum"] +
            0.20 * (sweet_spots / max(total_positions, 1)) +
            0.20 * (1 - supply_pressure[ward]["components"]["scenic_friction"])
        )
        # Regulatory damping: high reg probability reduces dev probability
        reg_damping = 1.0 - 0.4 * reg_prob
        dev_prob = min(1.0, raw_dev * reg_damping)

        # Ward saturation score (0-100)
        # Combines supply pressure with demand mismatch
        demand_supply_ratio = demand_idx / max(supply_idx, 0.01)
        if demand_supply_ratio > 1.5:
            # Demand outstrips supply → opportunity but also strain
            saturation = round(supply_idx * 100 * 0.8, 1)
        elif demand_supply_ratio < 0.7:
            # Oversupply relative to demand → high saturation risk
            saturation = round(min(supply_idx * 100 * 1.3, 100), 1)
        else:
            saturation = round(supply_idx * 100, 1)

        # Strategic classification — accounts for regulatory headwinds
        if demand_idx >= 0.6 and supply_idx >= 0.5:
            strategy = "saturated_hotspot"
            strategy_label = "Saturated hotspot — high demand, high pressure"
        elif demand_idx >= 0.6 and supply_idx < 0.5 and reg_prob >= 0.5:
            strategy = "contested_growth"
            strategy_label = "Contested growth — high demand, regulatory headwinds"
        elif demand_idx >= 0.6 and supply_idx < 0.5:
            strategy = "growth_opportunity"
            strategy_label = "Growth opportunity — high demand, room to grow"
        elif demand_idx < 0.4 and supply_idx >= 0.5:
            strategy = "oversaturated"
            strategy_label = "Oversaturated — low demand, high supply pressure"
        elif demand_idx < 0.4 and supply_idx < 0.3:
            strategy = "peripheral"
            strategy_label = "Peripheral — low demand, low supply"
        else:
            strategy = "balanced"
            strategy_label = "Balanced — moderate demand and supply"

        ward_models[ward] = {
            "name_en": WARD_EN[ward],
            "demand_index": demand_idx,
            "supply_pressure_index": supply_idx,
            "regulatory_tightening_prob": round(reg_prob, 3),
            "development_hotspot_prob": round(dev_prob, 3),
            "saturation_score": saturation,
            "projected_growth_pct": baseline_growth[ward],
            "strategy": strategy,
            "strategy_label": strategy_label,
        }

    # Print model summary
    print(f"\n  Ward risk-opportunity model:")
    print(f"  {'Ward':<12} {'Demand':>7} {'Supply':>7} {'Reg%':>6} {'Dev%':>6} {'Sat':>5} {'Strategy'}")
    print(f"  {'-'*12} {'-'*7} {'-'*7} {'-'*6} {'-'*6} {'-'*5} {'-'*20}")
    for ward in sorted(WARDS, key=lambda w: -ward_models[w]["saturation_score"]):
        m = ward_models[ward]
        print(f"  {ward:<12} {m['demand_index']:>7.3f} {m['supply_pressure_index']:>7.3f} "
              f"{m['regulatory_tightening_prob']*100:>5.1f}% {m['development_hotspot_prob']*100:>5.1f}% "
              f"{m['saturation_score']:>5.1f} {m['strategy']}")

    # ==================================================================
    # City-wide aggregation
    # ==================================================================
    city_demand = round(np.mean([latest_demand[w] for w in WARDS]), 3)
    city_supply = round(np.mean([supply_pressure[w]["supply_pressure_index"] for w in WARDS]), 3)
    city_reg = round(np.mean([ward_models[w]["regulatory_tightening_prob"] for w in WARDS]), 3)
    city_dev = round(np.mean([ward_models[w]["development_hotspot_prob"] for w in WARDS]), 3)
    city_sat = round(np.mean([ward_models[w]["saturation_score"] for w in WARDS]), 1)

    strategy_counts = {}
    for w in WARDS:
        s = ward_models[w]["strategy"]
        strategy_counts[s] = strategy_counts.get(s, 0) + 1

    # ==================================================================
    # Monthly time series (city-wide demand trend)
    # ==================================================================
    monthly_trend = []
    for year in [2023, 2024, 2025]:
        for month in MONTHS:
            key = f"{year}-{month:02d}"
            city_month_demand = np.mean([
                demand_index[w].get(key, {}).get("demand_index", 0)
                for w in WARDS
            ])
            city_month_visitors = sum([
                demand_index[w].get(key, {}).get("visitors_m", 0)
                for w in WARDS
            ])
            weighted_occ = round(sum(
                compute_ward_occupancy(MONTHLY_OCCUPANCY[month], ward_occ_modifiers[w])
                * WARD_DEMAND_WEIGHT[w]
                for w in WARDS
            ), 1)
            monthly_trend.append({
                "period": key,
                "year": year,
                "month": month,
                "month_name": MONTH_NAMES[month - 1],
                "demand_index": round(city_month_demand, 3),
                "visitors_m": round(city_month_visitors, 2),
                "occupancy": weighted_occ,
                "intl_share": round(INTL_SHARE[year] * 100, 1),
            })

    # ==================================================================
    # Save output
    # ==================================================================
    output = {
        "version": "1.0",
        "occupancy_source": occupancy_source,
        "methodology": (
            "Three-layer demand model: (1) Monthly demand index from published "
            "Kyoto tourism statistics (visitor counts, occupancy, international "
            "share, seasonality). (2) Supply pressure index from 8 supply-side "
            "components (saturation, growth, friction, risk, competition, "
            "regulatory gaps, stacking, tension). (3) Composite risk-opportunity "
            "model producing regulatory tightening probability, development "
            "hotspot probability, and strategic classification per ward."
        ),
        "data_sources": [
            "Kyoto City Tourism Association (kyokanko.or.jp) — visitor counts",
            "JNTO — international arrival statistics",
            "MLIT Accommodation Survey (宿泊旅行統計調査) — occupancy rates",
            "Kyoto Prefecture tourism statistics — seasonal patterns",
        ],
        "city_summary": {
            "mean_demand_index": city_demand,
            "mean_supply_pressure": city_supply,
            "mean_regulatory_prob": city_reg,
            "mean_development_prob": city_dev,
            "mean_saturation_score": city_sat,
            "strategy_distribution": strategy_counts,
            "annual_visitors_2025_m": ANNUAL_VISITORS[2025],
            "peak_occupancy_pct": max(MONTHLY_OCCUPANCY.values()),
            "intl_share_2025_pct": round(INTL_SHARE[2025] * 100, 1),
        },
        "seasonality": {k: v for k, v in MONTHLY_SEASONALITY.items()},
        "monthly_occupancy": {k: v for k, v in MONTHLY_OCCUPANCY.items()},
        "monthly_trend": monthly_trend,
        "by_ward": {
            ward: {
                **ward_models[ward],
                "supply_components": supply_pressure[ward]["components"],
                "supply_raw": supply_pressure[ward]["raw"],
                "demand_monthly": demand_index[ward],
            }
            for ward in WARDS
        },
    }

    with open(OUTPUT_PATH, "w", encoding="utf-8") as f:
        json.dump(output, f, ensure_ascii=False, indent=2)

    print(f"\n  Saved to {OUTPUT_PATH}")
    print(f"\n  City-wide summary:")
    print(f"    Mean demand index:     {city_demand:.3f}")
    print(f"    Mean supply pressure:  {city_supply:.3f}")
    print(f"    Mean regulatory prob:  {city_reg*100:.1f}%")
    print(f"    Mean development prob: {city_dev*100:.1f}%")
    print(f"    Mean saturation:       {city_sat:.1f}")
    print(f"    Strategy distribution: {strategy_counts}")
    print("=" * 70)


if __name__ == "__main__":
    main()
