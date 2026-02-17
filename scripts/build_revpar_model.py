"""
Build RevPAR & investment attractiveness model for Kyoto wards.

Combines:
  1. Published ADR/RevPAR data (Kyoto Tourism Association, MLIT)
  2. Published land prices (National Land Agency 公示地価)
  3. Kyoto City accommodation tax schedules (current + 2026 revision)
  4. Existing supply-side data (demand model, signals, risk scores)

Outputs:
  - data/revpar_model.json — per-ward ADR estimates, monthly RevPAR,
    accommodation tax impact, investment attractiveness scores.

Data sources (all published):
  - Kyoto Tourism Association / Travel Voice — city-wide ADR, RevPAR
  - MLIT Accommodation Survey (宿泊旅行統計調査) — occupancy rates
  - National Land Agency (国土交通省) — 公示地価 per ward
  - Kyoto City Accommodation Tax Ordinance (京都市宿泊税条例)
"""

import json
import os
import sys

sys.stdout.reconfigure(encoding="utf-8", line_buffering=True)

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEMAND_PATH = os.path.join(BASE_DIR, "data", "demand_model.json")
SIGNALS_PATH = os.path.join(BASE_DIR, "data", "strategic_signals.json")
RISK_PATH = os.path.join(BASE_DIR, "data", "risk_scores.json")
RAKUTEN_PATH = os.path.join(BASE_DIR, "data", "rakuten_prices.json")
OUTPUT_PATH = os.path.join(BASE_DIR, "data", "revpar_model.json")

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
# PUBLISHED DATA CONSTANTS
# ==========================================================================

# City-wide ADR (Average Daily Rate) — yen per night
# Source: Kyoto Tourism Association / Travel Voice (Jan 2025 report)
CITY_ADR = {
    2019: 15610,
    2023: 17403,
    2024: 20195,
    2025: 21200,  # Projected from +5% trend
}

# City-wide RevPAR — yen per available room-night
# Source: Kyoto Tourism Association
CITY_REVPAR = {
    2019: 12691,
    2023: 12774,
    2024: 15853,
}

# City-wide occupancy (%) — from MLIT Accommodation Survey
CITY_OCCUPANCY = {
    2019: 80.6,
    2023: 73.4,
    2024: 78.5,
}

# Monthly occupancy rates (%) — from MLIT, same as demand model
MONTHLY_OCCUPANCY = {
    1: 58.2, 2: 52.4, 3: 68.5, 4: 82.3, 5: 76.8, 6: 55.1,
    7: 63.4, 8: 71.2, 9: 60.7, 10: 78.9, 11: 83.6, 12: 62.5,
}

# ADR seasonal pricing factor — higher in peak months (demand-driven pricing)
# Derived from occupancy-ADR correlation in MLIT data
ADR_SEASON_FACTOR = {
    1: 0.92, 2: 0.88, 3: 1.02, 4: 1.18, 5: 1.10, 6: 0.88,
    7: 0.94, 8: 1.02, 9: 0.92, 10: 1.12, 11: 1.18, 12: 0.95,
}

# Ward land prices (yen/m²) — 2025 公示地価
# Source: National Land Agency via tochidai.info
WARD_LAND_PRICE = {
    "下京区": 2454928,
    "中京区": 1977214,
    "東山区": 1245000,
    "南区": 758800,
    "上京区": 614000,
    "左京区": 283945,
    "北区": 273491,
    "西京区": 251292,
    "右京区": 247588,
    "伏見区": 196217,
    "山科区": 160346,
}

# Land price year-over-year change (%)
WARD_LAND_CHANGE = {
    "下京区": 9.28, "中京区": 8.05, "東山区": 10.31,
    "南区": 8.81, "上京区": 7.17, "左京区": 2.97,
    "北区": 2.77, "西京区": 3.22, "右京区": 3.15,
    "伏見区": 4.05, "山科区": 2.97,
}

# Ward tourism demand weight — from demand model
WARD_DEMAND_WEIGHT = {
    "下京区": 0.22, "東山区": 0.18, "中京区": 0.16,
    "左京区": 0.10, "右京区": 0.09, "上京区": 0.07,
    "北区": 0.06, "伏見区": 0.05, "南区": 0.03,
    "山科区": 0.02, "西京区": 0.02,
}

# Accommodation tax schedules
# (threshold, tax_amount) — tax applies if room rate < threshold
TAX_CURRENT = [
    (20000, 200),
    (50000, 500),
    (float("inf"), 1000),
]

# New schedule effective 2026-03-01
TAX_2026 = [
    (6000, 200),
    (20000, 400),
    (50000, 1000),
    (100000, 4000),
    (float("inf"), 10000),
]


def compute_tax(adr, schedule):
    """Compute accommodation tax for a given ADR and tax schedule."""
    for threshold, tax in schedule:
        if adr < threshold:
            return tax
    return schedule[-1][1]


def compute_ward_occupancy(base_occ, modifier):
    """Apply ward modifier to base occupancy, clamped to 25-95%."""
    return round(min(max(base_occ * modifier, 25.0), 95.0), 1)


def main():
    print("=" * 70)
    print("BUILD REVPAR MODEL (v1.1)")
    print("=" * 70)

    # Load existing data
    with open(DEMAND_PATH, "r", encoding="utf-8") as f:
        demand = json.load(f)
    with open(SIGNALS_PATH, "r", encoding="utf-8") as f:
        signals = json.load(f)
    with open(RISK_PATH, "r", encoding="utf-8") as f:
        risk = json.load(f)

    # ==================================================================
    # STEP 1: Ward-Level ADR Estimation
    # ==================================================================
    print("\n  STEP 1: Estimating ward-level ADR...")

    # Compute ADR modifier for each ward from 3 observable proxies
    ward_adr_modifiers = {}
    for ward in WARDS:
        ws = signals["wards"].get(ward, {})
        sat = ws.get("saturation", {})

        # Proxy 1: Accommodation type mix (40% weight)
        # Wards with more hotel/ryokan vs simple_lodging have higher ADR
        hotel_ryokan = sat.get("hotel_ryokan", 0)
        simple_lodging = sat.get("simple_lodging", 0)
        total = max(hotel_ryokan + simple_lodging, 1)
        hotel_ratio = hotel_ryokan / total
        # Normalize: city-wide hotel_ryokan ratio is ~17%
        type_score = min(hotel_ratio / 0.17, 2.0) / 2.0  # 0-1 scale

        # Proxy 2: Tourism demand weight (35% weight)
        demand_weight = WARD_DEMAND_WEIGHT[ward]
        # Normalize: max is 0.22 (Shimogyo)
        demand_score = demand_weight / 0.22

        # Proxy 3: Land price tier (25% weight)
        land_price = WARD_LAND_PRICE[ward]
        max_land = max(WARD_LAND_PRICE.values())
        land_score = land_price / max_land

        # Composite modifier (0-1 scale)
        raw_modifier = (
            0.40 * type_score +
            0.35 * demand_score +
            0.25 * land_score
        )

        # Map to 0.6-1.4 range around city ADR
        ward_modifier = 0.6 + raw_modifier * 0.8
        ward_adr_modifiers[ward] = round(ward_modifier, 3)

    # Compute ward ADR estimates
    ward_adr = {}
    for ward in WARDS:
        ward_adr[ward] = round(CITY_ADR[2024] * ward_adr_modifiers[ward])

    print(f"\n  Ward ADR estimates (2024 base, city-wide = ¥{CITY_ADR[2024]:,}):")
    for ward in sorted(WARDS, key=lambda w: -ward_adr[w]):
        print(f"    {ward} ({WARD_EN[ward]}): "
              f"¥{ward_adr[ward]:,} "
              f"(modifier={ward_adr_modifiers[ward]:.3f})")

    # ==================================================================
    # STEP 1b: Ward-Level Occupancy Estimation
    # ==================================================================
    print("\n  STEP 1b: Estimating ward-level occupancy modifiers...")

    # Same 3-proxy pattern as ADR, but mapped to tighter 0.85-1.15 range
    # because occupancy varies less across wards than ADR does
    ward_occ_modifiers = {}
    max_total = max(
        signals["wards"][w]["saturation"]["total"] for w in WARDS
    )
    for ward in WARDS:
        ws = signals["wards"].get(ward, {})
        sat_total = ws.get("saturation", {}).get("total", 0)

        # Proxy 1: Tourism demand weight (40%) — high-demand wards fill rooms
        demand_score = WARD_DEMAND_WEIGHT[ward] / 0.22

        # Proxy 2: Saturation inverse (35%) — fewer facilities = higher occupancy
        sat_ratio = sat_total / max(max_total, 1)
        vacancy_score = 1.0 - sat_ratio

        # Proxy 3: Land price tier (25%) — premium locations fill faster
        land_score = WARD_LAND_PRICE[ward] / max(WARD_LAND_PRICE.values())

        raw = (
            0.40 * demand_score +
            0.35 * vacancy_score +
            0.25 * land_score
        )

        # Map to 0.85-1.15 range around city-wide occupancy
        modifier = 0.85 + raw * 0.30
        ward_occ_modifiers[ward] = round(modifier, 3)

    print(f"\n  Ward occupancy modifiers (city-wide base = {CITY_OCCUPANCY[2024]}%):")
    for ward in sorted(WARDS, key=lambda w: -ward_occ_modifiers[w]):
        base_nov = MONTHLY_OCCUPANCY[11]
        ward_occ = compute_ward_occupancy(base_nov, ward_occ_modifiers[ward])
        annual_est = round(sum(
            compute_ward_occupancy(MONTHLY_OCCUPANCY[m], ward_occ_modifiers[ward])
            for m in MONTHS
        ) / 12, 1)
        print(f"    {ward} ({WARD_EN[ward]}): "
              f"modifier={ward_occ_modifiers[ward]:.3f}, "
              f"Nov={ward_occ}%, annual est={annual_est}%")

    # ==================================================================
    # STEP 1c: ADR Calibration with Rakuten Observed Data (optional)
    # ==================================================================
    adr_source = {w: "proxy" for w in WARDS}

    if os.path.isfile(RAKUTEN_PATH):
        try:
            with open(RAKUTEN_PATH, "r", encoding="utf-8") as f:
                rakuten = json.load(f)

            if rakuten.get("status") == "complete" and rakuten.get("by_ward"):
                print("\n  STEP 1c: Calibrating ADR with Rakuten observed data...")
                rakuten_wards = rakuten["by_ward"]
                calibrated_count = 0

                print(f"\n  {'Ward':<12} {'Proxy':>10} {'Observed':>10} "
                      f"{'Calibrated':>12} {'Source':<12}")
                print(f"  {'-'*12} {'-'*10} {'-'*10} {'-'*12} {'-'*12}")

                for ward in sorted(WARDS, key=lambda w: -ward_adr[w]):
                    rw = rakuten_wards.get(ward, {})
                    observed_median = rw.get("adr_median")
                    hotel_count = rw.get("hotel_count", 0)
                    proxy_val = ward_adr[ward]

                    if observed_median and hotel_count >= 5:
                        # Weighted blend: 60% observed, 40% proxy
                        calibrated = round(0.6 * observed_median + 0.4 * proxy_val)
                        ward_adr[ward] = calibrated
                        adr_source[ward] = "calibrated"
                        calibrated_count += 1
                        print(f"  {WARD_EN[ward]:<12} "
                              f"¥{proxy_val:>9,} "
                              f"¥{observed_median:>9,} "
                              f"¥{calibrated:>11,} "
                              f"calibrated ({hotel_count} hotels)")
                    elif observed_median:
                        print(f"  {WARD_EN[ward]:<12} "
                              f"¥{proxy_val:>9,} "
                              f"¥{observed_median:>9,} "
                              f"{'—':>12} "
                              f"proxy only (<5 hotels)")
                    else:
                        print(f"  {WARD_EN[ward]:<12} "
                              f"¥{proxy_val:>9,} "
                              f"{'—':>10} "
                              f"{'—':>12} "
                              f"proxy only (no data)")

                print(f"\n    Calibrated {calibrated_count}/{len(WARDS)} wards "
                      f"with Rakuten data")
            else:
                print("\n  STEP 1c: Rakuten data present but incomplete — "
                      "using proxy ADR only")
        except (json.JSONDecodeError, KeyError) as e:
            print(f"\n  STEP 1c: Could not load Rakuten data ({e}) — "
                  "using proxy ADR only")
    else:
        print("\n  STEP 1c: No Rakuten data (data/rakuten_prices.json) — "
              "using proxy ADR only")

    # ==================================================================
    # STEP 2: Monthly RevPAR Computation
    # ==================================================================
    print("\n  STEP 2: Computing monthly RevPAR...")

    # ADR year ratios (relative to 2024 base)
    adr_year_ratio = {
        2023: CITY_ADR[2023] / CITY_ADR[2024],  # ~0.862
        2024: 1.0,
        2025: CITY_ADR[2025] / CITY_ADR[2024],  # ~1.050
    }

    ward_monthly = {}
    for ward in WARDS:
        monthly = {}
        for year in [2023, 2024, 2025]:
            for month in MONTHS:
                key = f"{year}-{month:02d}"
                occ = compute_ward_occupancy(
                    MONTHLY_OCCUPANCY[month], ward_occ_modifiers[ward]
                )
                season = ADR_SEASON_FACTOR[month]
                yr_ratio = adr_year_ratio[year]

                month_adr = round(ward_adr[ward] * yr_ratio * season)
                month_revpar = round(month_adr * occ / 100)

                tax_current = compute_tax(month_adr, TAX_CURRENT)
                tax_2026 = compute_tax(month_adr, TAX_2026)

                monthly[key] = {
                    "adr": month_adr,
                    "revpar": month_revpar,
                    "occupancy": occ,
                    "tax_current": tax_current,
                    "tax_2026": tax_2026,
                }

        ward_monthly[ward] = monthly

    # Print latest RevPAR snapshot
    print(f"\n  Monthly RevPAR (2024-11, peak autumn):")
    for ward in sorted(WARDS, key=lambda w: -ward_monthly[w]["2024-11"]["revpar"]):
        m = ward_monthly[ward]["2024-11"]
        print(f"    {ward}: ADR=¥{m['adr']:,}, RevPAR=¥{m['revpar']:,}, "
              f"Occ={m['occupancy']}%")

    # ==================================================================
    # STEP 3: Accommodation Tax Impact
    # ==================================================================
    print("\n  STEP 3: Computing tax impact...")

    ward_tax = {}
    for ward in WARDS:
        adr = ward_adr[ward]
        tax_cur = compute_tax(adr, TAX_CURRENT)
        tax_new = compute_tax(adr, TAX_2026)

        tax_pct_cur = round(tax_cur / adr * 100, 2)
        tax_pct_new = round(tax_new / adr * 100, 2)

        if tax_cur > 0:
            tax_increase = round((tax_new - tax_cur) / tax_cur * 100, 1)
        else:
            tax_increase = 0

        # Estimate annual tax revenue for ward
        # (facilities × 365 × occupancy × tax_per_night)
        ws = signals["wards"].get(ward, {})
        facilities = ws.get("saturation", {}).get("total", 0)
        annual_occ = sum(
            compute_ward_occupancy(MONTHLY_OCCUPANCY[m], ward_occ_modifiers[ward])
            for m in MONTHS
        ) / 12 / 100
        annual_tax_cur = round(facilities * 365 * annual_occ * tax_cur)
        annual_tax_new = round(facilities * 365 * annual_occ * tax_new)

        ward_tax[ward] = {
            "tax_current": tax_cur,
            "tax_2026": tax_new,
            "tax_pct_current": tax_pct_cur,
            "tax_pct_2026": tax_pct_new,
            "tax_increase_pct": tax_increase,
            "annual_revenue_current": annual_tax_cur,
            "annual_revenue_2026": annual_tax_new,
        }

    print(f"\n  Tax impact (current → 2026):")
    print(f"  {'Ward':<12} {'ADR':>8} {'Tax Now':>8} {'Tax 2026':>9} {'Increase':>9} {'Ann.Rev Now':>12} {'Ann.Rev 2026':>13}")
    print(f"  {'-'*12} {'-'*8} {'-'*8} {'-'*9} {'-'*9} {'-'*12} {'-'*13}")
    for ward in sorted(WARDS, key=lambda w: -ward_tax[w]["tax_increase_pct"]):
        t = ward_tax[ward]
        print(f"  {ward:<12} ¥{ward_adr[ward]:>6,} ¥{t['tax_current']:>6,} "
              f"¥{t['tax_2026']:>7,} {t['tax_increase_pct']:>+8.1f}% "
              f"¥{t['annual_revenue_current']:>10,} ¥{t['annual_revenue_2026']:>11,}")

    # ==================================================================
    # STEP 4: Investment Attractiveness Score
    # ==================================================================
    print("\n  STEP 4: Computing investment attractiveness...")

    # Gather normalized components across all wards first
    all_revpar = {w: ward_monthly[w]["2024-11"]["revpar"] for w in WARDS}
    max_revpar = max(all_revpar.values())

    # Revenue-to-land ratio: annual RevPAR per ¥M land cost
    all_rev_land = {}
    for ward in WARDS:
        annual_revpar = sum(
            ward_monthly[ward][f"2024-{m:02d}"]["revpar"] for m in MONTHS
        )
        land_m = WARD_LAND_PRICE[ward] / 1_000_000  # in millions
        all_rev_land[ward] = annual_revpar / max(land_m, 0.01)
    max_rev_land = max(all_rev_land.values())

    # Saturation from signals (inverse = headroom)
    all_sat = {}
    max_total = max(
        signals["wards"][w]["saturation"]["total"] for w in WARDS
    )
    for ward in WARDS:
        ws = signals["wards"][ward]
        all_sat[ward] = ws["saturation"]["total"] / max(max_total, 1)

    ward_attractiveness = {}
    for ward in WARDS:
        dm = demand.get("by_ward", {}).get(ward, {})
        ws = signals["wards"].get(ward, {})

        # Component 1: RevPAR performance (25%)
        revpar_score = all_revpar[ward] / max(max_revpar, 1)

        # Component 2: Revenue-to-land ratio (25%)
        rev_land_score = all_rev_land[ward] / max(max_rev_land, 0.01)

        # Component 3: Supply headroom (20%) — inverse of saturation
        headroom_score = 1.0 - all_sat[ward]

        # Component 4: Regulatory stability (15%)
        reg_prob = dm.get("regulatory_tightening_prob", 0.5)
        reg_stability = 1.0 - reg_prob

        # Component 5: Growth momentum (15%)
        growth_ratio = ws.get("growth", {}).get("ratio", 0)
        growth_score = min(growth_ratio / 1.5, 1.0)

        # Composite (0-100)
        score = round((
            0.25 * revpar_score +
            0.25 * rev_land_score +
            0.20 * headroom_score +
            0.15 * reg_stability +
            0.15 * growth_score
        ) * 100, 1)

        if score >= 70:
            label = "High"
        elif score >= 40:
            label = "Moderate"
        else:
            label = "Challenging"

        ward_attractiveness[ward] = {
            "score": score,
            "label": label,
            "components": {
                "revpar_performance": round(revpar_score * 100, 1),
                "revenue_to_land": round(rev_land_score * 100, 1),
                "supply_headroom": round(headroom_score * 100, 1),
                "regulatory_stability": round(reg_stability * 100, 1),
                "growth_momentum": round(growth_score * 100, 1),
            },
        }

    print(f"\n  Investment attractiveness ranking:")
    print(f"  {'Rank':>4} {'Ward':<12} {'Score':>6} {'Label':<12} {'RevPAR':>7} {'Rev/Land':>9} {'Headroom':>9} {'Reg.Stab':>9} {'Growth':>7}")
    print(f"  {'-'*4} {'-'*12} {'-'*6} {'-'*12} {'-'*7} {'-'*9} {'-'*9} {'-'*9} {'-'*7}")
    for rank, ward in enumerate(
        sorted(WARDS, key=lambda w: -ward_attractiveness[w]["score"]), 1
    ):
        a = ward_attractiveness[ward]
        c = a["components"]
        print(f"  {rank:>4} {ward:<12} {a['score']:>5.1f} {a['label']:<12} "
              f"{c['revpar_performance']:>6.1f} {c['revenue_to_land']:>8.1f} "
              f"{c['supply_headroom']:>8.1f} {c['regulatory_stability']:>8.1f} "
              f"{c['growth_momentum']:>6.1f}")

    # ==================================================================
    # STEP 5: City-wide aggregation and monthly trend
    # ==================================================================
    print("\n  STEP 5: City-wide aggregation...")

    # City-wide monthly RevPAR trend (weighted average across wards)
    city_monthly_trend = []
    for year in [2023, 2024, 2025]:
        for month in MONTHS:
            key = f"{year}-{month:02d}"

            # Weighted average across wards by demand weight
            weighted_adr = sum(
                ward_monthly[w][key]["adr"] * WARD_DEMAND_WEIGHT[w]
                for w in WARDS
            )
            weighted_revpar = sum(
                ward_monthly[w][key]["revpar"] * WARD_DEMAND_WEIGHT[w]
                for w in WARDS
            )

            # Use the most common tax bracket
            avg_adr = round(weighted_adr)
            tax_cur = compute_tax(avg_adr, TAX_CURRENT)
            tax_new = compute_tax(avg_adr, TAX_2026)

            # Weighted average occupancy across wards
            weighted_occ = round(sum(
                compute_ward_occupancy(MONTHLY_OCCUPANCY[month], ward_occ_modifiers[w])
                * WARD_DEMAND_WEIGHT[w]
                for w in WARDS
            ), 1)

            city_monthly_trend.append({
                "period": key,
                "year": year,
                "month": month,
                "month_name": MONTH_NAMES[month - 1],
                "adr": avg_adr,
                "revpar": round(weighted_revpar),
                "occupancy": weighted_occ,
                "tax_current": tax_cur,
                "tax_2026": tax_new,
            })

    # City averages
    city_avg_adr = round(sum(ward_adr[w] * WARD_DEMAND_WEIGHT[w] for w in WARDS))
    city_avg_attractiveness = round(
        sum(ward_attractiveness[w]["score"] for w in WARDS) / len(WARDS), 1
    )
    city_tax_cur = compute_tax(city_avg_adr, TAX_CURRENT)
    city_tax_new = compute_tax(city_avg_adr, TAX_2026)
    city_total_annual_tax_cur = sum(ward_tax[w]["annual_revenue_current"] for w in WARDS)
    city_total_annual_tax_new = sum(ward_tax[w]["annual_revenue_2026"] for w in WARDS)

    adr_growth_yoy = round((CITY_ADR[2024] - CITY_ADR[2023]) / CITY_ADR[2023] * 100, 1)

    print(f"\n  City-wide summary:")
    print(f"    ADR 2024: ¥{CITY_ADR[2024]:,}")
    print(f"    RevPAR 2024: ¥{CITY_REVPAR[2024]:,}")
    print(f"    ADR growth YoY: {adr_growth_yoy}%")
    print(f"    Mean attractiveness: {city_avg_attractiveness}")
    print(f"    Tax revenue current: ¥{city_total_annual_tax_cur:,}")
    print(f"    Tax revenue 2026: ¥{city_total_annual_tax_new:,}")

    # ==================================================================
    # Save output
    # ==================================================================
    output = {
        "version": "1.1",
        "methodology": (
            "RevPAR model built from published data: "
            "(1) City-wide ADR/RevPAR from Kyoto Tourism Association (2024 report). "
            "(2) Ward ADR estimated via 3 observable proxies — accommodation type mix (40%), "
            "tourism demand weight (35%), land price tier (25%) — anchored to published city-wide ADR. "
            "(3) Ward occupancy estimated via 3 proxies — demand weight (40%), "
            "saturation inverse (35%), land price (25%) — mapped to 0.85-1.15 range. "
            "(4) Monthly RevPAR = ward ADR × year ratio × seasonal pricing × ward occupancy. "
            "(5) Land prices from National Land Agency 公示地価 (2025). "
            "(6) Tax impact from Kyoto City accommodation tax ordinance (current + 2026 revision). "
            "(7) Investment attractiveness from 5 components: RevPAR (25%), revenue/land (25%), "
            "supply headroom (20%), regulatory stability (15%), growth momentum (15%)."
        ),
        "data_sources": [
            "Kyoto Tourism Association — ADR ¥20,195, RevPAR ¥15,853 (2024)",
            "MLIT Accommodation Survey (宿泊旅行統計調査) — monthly occupancy",
            "National Land Agency 公示地価 (2025) — ward land prices",
            "Kyoto City Accommodation Tax Ordinance (京都市宿泊税条例)",
        ],
        "city_summary": {
            "adr_2024": CITY_ADR[2024],
            "revpar_2024": CITY_REVPAR[2024],
            "occupancy_2024": CITY_OCCUPANCY[2024],
            "adr_growth_yoy": adr_growth_yoy,
            "weighted_adr": city_avg_adr,
            "tax_current": city_tax_cur,
            "tax_2026": city_tax_new,
            "annual_tax_revenue_current": city_total_annual_tax_cur,
            "annual_tax_revenue_2026": city_total_annual_tax_new,
            "mean_attractiveness": city_avg_attractiveness,
        },
        "tax_schedules": {
            "current": {
                "name": "Current (until Feb 2026)",
                "brackets": [
                    {"threshold": 20000, "tax": 200},
                    {"threshold": 50000, "tax": 500},
                    {"threshold": None, "tax": 1000},
                ],
            },
            "2026": {
                "name": "Revised (from Mar 2026)",
                "brackets": [
                    {"threshold": 6000, "tax": 200},
                    {"threshold": 20000, "tax": 400},
                    {"threshold": 50000, "tax": 1000},
                    {"threshold": 100000, "tax": 4000},
                    {"threshold": None, "tax": 10000},
                ],
            },
        },
        "monthly_trend": city_monthly_trend,
        "by_ward": {},
    }

    for ward in WARDS:
        ward_annual_occ = round(sum(
            compute_ward_occupancy(MONTHLY_OCCUPANCY[m], ward_occ_modifiers[ward])
            for m in MONTHS
        ) / 12, 1)
        output["by_ward"][ward] = {
            "name_en": WARD_EN[ward],
            "adr_estimate": ward_adr[ward],
            "adr_source": adr_source[ward],
            "adr_modifier": ward_adr_modifiers[ward],
            "occupancy_modifier": ward_occ_modifiers[ward],
            "occupancy_annual_est": ward_annual_occ,
            "revpar_latest": ward_monthly[ward]["2024-11"]["revpar"],
            "land_price_m2": WARD_LAND_PRICE[ward],
            "land_price_change_pct": WARD_LAND_CHANGE[ward],
            "tax_current": ward_tax[ward]["tax_current"],
            "tax_2026": ward_tax[ward]["tax_2026"],
            "tax_pct_current": ward_tax[ward]["tax_pct_current"],
            "tax_pct_2026": ward_tax[ward]["tax_pct_2026"],
            "tax_increase_pct": ward_tax[ward]["tax_increase_pct"],
            "annual_tax_current": ward_tax[ward]["annual_revenue_current"],
            "annual_tax_2026": ward_tax[ward]["annual_revenue_2026"],
            "attractiveness_score": ward_attractiveness[ward]["score"],
            "attractiveness_label": ward_attractiveness[ward]["label"],
            "attractiveness_components": ward_attractiveness[ward]["components"],
            "revpar_monthly": ward_monthly[ward],
        }

    with open(OUTPUT_PATH, "w", encoding="utf-8") as f:
        json.dump(output, f, ensure_ascii=False, indent=2)

    print(f"\n  Saved to {OUTPUT_PATH}")
    print("=" * 70)


if __name__ == "__main__":
    main()
