"""
Analyze Hotel Business Act permit data: temporal trends, spatial patterns,
and comparison with minpaku and OSM hotel layers.

Produces a 3-way comparison across all three regulatory channels:
- Hotels/Ryokan (旅館・ホテル) — traditional hospitality
- Simple lodging (簡易宿所) — intermediate category
- Minpaku (住宅宿泊事業) — residential accommodation sharing
"""

import json
import os
import sys
from datetime import datetime, timedelta
import geopandas as gpd
import numpy as np
import pandas as pd

sys.stdout.reconfigure(line_buffering=True)

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PERMITS_PATH = os.path.join(BASE_DIR, "data", "hotel_permits_enriched.geojson")
MINPAKU_PATH = os.path.join(BASE_DIR, "data", "minpaku_enriched.geojson")
HOTELS_PATH = os.path.join(BASE_DIR, "data", "hotels_enriched.geojson")
OUTPUT_PATH = os.path.join(BASE_DIR, "data", "hotel_permit_stats.json")


def pct(count, total):
    return round(100 * count / total, 1) if total > 0 else 0


def main():
    permits = gpd.read_file(PERMITS_PATH)
    minpaku = gpd.read_file(MINPAKU_PATH)
    osm_hotels = gpd.read_file(HOTELS_PATH)

    print("=" * 70)
    print("HOTEL PERMIT ANALYSIS")
    print("=" * 70)
    print(f"  Permits: {len(permits)}")
    print(f"  Minpaku units: {len(minpaku)}")
    print(f"  OSM hotels: {len(osm_hotels)}")

    hotel_ryokan = permits[permits["type_en"] == "hotel_ryokan"]
    simple_lodging = permits[permits["type_en"] == "simple_lodging"]

    # ===================================================================
    # A. TEMPORAL PROFILE
    # ===================================================================
    print("\n" + "=" * 70)
    print("A. TEMPORAL PROFILE (permits by year)")
    print("=" * 70)

    permits["permit_year"] = permits["permit_year"].astype("Int64")

    # Decade bins
    print(f"\n  {'Decade':<12} {'Hotel/Ryokan':>13} {'Simple Lodging':>15} {'Total':>8}")
    print(f"  {'-'*12} {'-'*13} {'-'*15} {'-'*8}")

    decades = list(range(1930, 2030, 10))
    for d in decades:
        hr = len(hotel_ryokan[(hotel_ryokan["permit_year"] >= d) & (hotel_ryokan["permit_year"] < d + 10)])
        sl = len(simple_lodging[(simple_lodging["permit_year"] >= d) & (simple_lodging["permit_year"] < d + 10)])
        total = hr + sl
        if total > 0:
            print(f"  {d}s{'':<7} {hr:>13} {sl:>15} {total:>8}")

    # Year-by-year for 2010-2026
    print(f"\n  Year-by-year (2010-2026):")
    print(f"  {'Year':<6} {'Hotel/Ryokan':>13} {'Simple Lodging':>15} {'Total':>8} {'Cumulative':>12}")
    print(f"  {'-'*6} {'-'*13} {'-'*15} {'-'*8} {'-'*12}")

    cumulative = len(permits[permits["permit_year"] < 2010])
    for y in range(2010, 2027):
        hr = len(hotel_ryokan[hotel_ryokan["permit_year"] == y])
        sl = len(simple_lodging[simple_lodging["permit_year"] == y])
        total = hr + sl
        cumulative += total
        if total > 0:
            print(f"  {y:<6} {hr:>13} {sl:>15} {total:>8} {cumulative:>12}")

    # ===================================================================
    # B. 3-WAY SPATIAL COMPARISON
    # ===================================================================
    print("\n" + "=" * 70)
    print("B. 3-WAY SPATIAL COMPARISON")
    print("=" * 70)

    datasets = [
        ("Hotel/Ryokan (permit)", hotel_ryokan),
        ("Simple lodging (permit)", simple_lodging),
        ("Minpaku", minpaku),
        ("Hotels (OSM)", osm_hotels),
    ]

    print(f"\n  {'Category':<27} {'Count':>6} {'Scenic%':>8} {'Comm%':>7} {'Res%':>6} {'Ind%':>6}")
    print(f"  {'-'*27} {'-'*6} {'-'*8} {'-'*7} {'-'*6} {'-'*6}")

    for label, df in datasets:
        n = len(df)
        scenic = pct(int(df["in_scenic"].sum()), n)
        comm = pct(int((df["zone_class"] == "commercial").sum()), n)
        res = pct(int((df["zone_class"] == "residential").sum()), n)
        ind = pct(int((df["zone_class"] == "industrial").sum()), n)
        print(f"  {label:<27} {n:>6} {scenic:>7.1f}% {comm:>6.1f}% {res:>5.1f}% {ind:>5.1f}%")

    # Friction zone comparison
    print(f"\n  Residential + Scenic (friction zone):")
    for label, df in datasets:
        n = len(df)
        friction = int(((df["zone_class"] == "residential") & (df["in_scenic"] == True)).sum())
        print(f"    {label}: {friction} ({pct(friction, n)}%)")

    # ===================================================================
    # C. WARD-LEVEL DENSITY
    # ===================================================================
    print("\n" + "=" * 70)
    print("C. WARD-LEVEL DENSITY")
    print("=" * 70)

    wards = sorted(permits["ward"].unique())
    print(f"\n  {'Ward':<10} {'H/R Permits':>12} {'Simple Ldg':>11} {'Minpaku':>8} {'OSM Hotels':>11}")
    print(f"  {'-'*10} {'-'*12} {'-'*11} {'-'*8} {'-'*11}")

    for ward in wards:
        if not ward or ward == "nan":
            continue
        hr = len(hotel_ryokan[hotel_ryokan["ward"] == ward])
        sl = len(simple_lodging[simple_lodging["ward"] == ward])

        # Minpaku ward extraction
        mp_ward = minpaku[minpaku["address"].str.contains(ward, na=False)] if ward else minpaku.iloc[0:0]
        mp = len(mp_ward)

        # OSM hotel ward
        osm_ward = osm_hotels[osm_hotels["ward"] == ward] if "ward" in osm_hotels.columns else osm_hotels.iloc[0:0]
        osm = len(osm_ward)

        print(f"  {ward:<10} {hr:>12} {sl:>11} {mp:>8} {osm:>11}")

    # ===================================================================
    # D. TEMPORAL GROWTH IN SCENIC ZONES
    # ===================================================================
    print("\n" + "=" * 70)
    print("D. SCENIC ZONE SHARE OVER TIME")
    print("=" * 70)

    print(f"\n  {'Period':<15} {'Total':>6} {'Scenic':>7} {'Scenic%':>8}")
    print(f"  {'-'*15} {'-'*6} {'-'*7} {'-'*8}")

    periods = [
        ("Pre-2000", (0, 2000)),
        ("2000-2009", (2000, 2010)),
        ("2010-2014", (2010, 2015)),
        ("2015-2017", (2015, 2018)),
        ("2018 (law)", (2018, 2019)),
        ("2019 (peak)", (2019, 2020)),
        ("2020-2022 (COVID)", (2020, 2023)),
        ("2023-2026", (2023, 2027)),
    ]

    for label, (y_start, y_end) in periods:
        mask = (permits["permit_year"] >= y_start) & (permits["permit_year"] < y_end)
        subset = permits[mask]
        n = len(subset)
        if n == 0:
            continue
        scenic = int(subset["in_scenic"].sum())
        print(f"  {label:<15} {n:>6} {scenic:>7} {pct(scenic, n):>7.1f}%")

    # ===================================================================
    # E. SIMPLE LODGING EXPLOSION
    # ===================================================================
    print("\n" + "=" * 70)
    print("E. SIMPLE LODGING (KANI SHUKUSHO) GROWTH")
    print("=" * 70)

    # How many simple lodging permits were issued after minpaku law (2018)?
    sl_pre2018 = len(simple_lodging[simple_lodging["permit_year"] < 2018])
    sl_post2018 = len(simple_lodging[simple_lodging["permit_year"] >= 2018])
    sl_post2015 = len(simple_lodging[simple_lodging["permit_year"] >= 2015])

    print(f"\n  Simple lodging permits:")
    print(f"    Pre-2015: {len(simple_lodging) - sl_post2015}")
    print(f"    2015-2017 (pre-minpaku law): {sl_post2015 - sl_post2018}")
    print(f"    2018+ (post-minpaku law): {sl_post2018}")
    print(f"    Total: {len(simple_lodging)}")

    # Scenic distribution of simple lodging vs minpaku
    sl_scenic = pct(int(simple_lodging["in_scenic"].sum()), len(simple_lodging))
    mp_scenic = pct(int(minpaku["in_scenic"].sum()), len(minpaku))
    print(f"\n  Scenic zone share:")
    print(f"    Simple lodging: {sl_scenic}%")
    print(f"    Minpaku: {mp_scenic}%")
    print(f"    Gap: {sl_scenic - mp_scenic:+.1f}pp")

    # Commercial zone
    sl_comm = pct(int((simple_lodging["zone_class"] == "commercial").sum()), len(simple_lodging))
    mp_comm = pct(int((minpaku["zone_class"] == "commercial").sum()), len(minpaku))
    print(f"\n  Commercial zone share:")
    print(f"    Simple lodging: {sl_comm}%")
    print(f"    Minpaku: {mp_comm}%")
    print(f"    Gap: {sl_comm - mp_comm:+.1f}pp")

    # ===================================================================
    # F. PERMIT VELOCITY METRICS
    # ===================================================================
    print("\n" + "=" * 70)
    print("F. PERMIT VELOCITY METRICS")
    print("=" * 70)

    # Parse permit dates for velocity computation
    permit_dates = pd.to_datetime(permits["permit_date"], errors="coerce")
    today = pd.Timestamp.now()

    # Define trailing windows
    windows = {
        "trailing_3m": today - pd.DateOffset(months=3),
        "trailing_6m": today - pd.DateOffset(months=6),
        "trailing_12m": today - pd.DateOffset(months=12),
    }
    prior_12m_start = today - pd.DateOffset(months=24)
    prior_12m_end = today - pd.DateOffset(months=12)

    def compute_velocity(date_series):
        """Compute velocity metrics for a set of permit dates."""
        valid = date_series.dropna()
        result = {}
        for window_name, cutoff in windows.items():
            result[window_name] = int((valid >= cutoff).sum())

        t12 = result["trailing_12m"]
        result["rate_per_month_12m"] = round(t12 / 12, 1)

        # YoY: current 12m vs prior 12m
        prior_count = int(((valid >= prior_12m_start) & (valid < prior_12m_end)).sum())
        if prior_count > 0:
            result["yoy_change_pct"] = round((t12 - prior_count) / prior_count * 100, 1)
        else:
            result["yoy_change_pct"] = None

        # Classify momentum
        if t12 < 2:
            result["momentum"] = "dormant"
        elif result["yoy_change_pct"] is None:
            result["momentum"] = "steady"
        elif result["yoy_change_pct"] > 20:
            result["momentum"] = "accelerating"
        elif result["yoy_change_pct"] < -20:
            result["momentum"] = "decelerating"
        else:
            result["momentum"] = "steady"

        return result

    # City-wide velocity
    city_velocity = compute_velocity(permit_dates)

    print(f"\n  City-wide permit velocity:")
    print(f"    Trailing 3m: {city_velocity['trailing_3m']} permits")
    print(f"    Trailing 6m: {city_velocity['trailing_6m']} permits")
    print(f"    Trailing 12m: {city_velocity['trailing_12m']} permits")
    print(f"    Rate: {city_velocity['rate_per_month_12m']} permits/month")
    if city_velocity["yoy_change_pct"] is not None:
        print(f"    YoY change: {city_velocity['yoy_change_pct']:+.1f}%")
    print(f"    Momentum: {city_velocity['momentum']}")

    # Per-ward velocity
    ward_velocity = {}
    wards_list = [
        "上京区", "下京区", "中京区", "伏見区", "北区",
        "南区", "右京区", "山科区", "左京区", "東山区", "西京区",
    ]
    ward_en = {
        "上京区": "Kamigyo", "下京区": "Shimogyo", "中京区": "Nakagyo",
        "伏見区": "Fushimi", "北区": "Kita", "南区": "Minami",
        "右京区": "Ukyo", "山科区": "Yamashina", "左京区": "Sakyo",
        "東山区": "Higashiyama", "西京区": "Nishikyo",
    }

    for ward in wards_list:
        ward_mask = permits["ward"] == ward
        ward_dates = permit_dates[ward_mask]
        ward_velocity[ward] = compute_velocity(ward_dates)

    print(f"\n  Per-ward velocity (trailing 12m):")
    print(f"  {'Ward':<12} {'12m':>5} {'Rate/m':>7} {'YoY%':>8} {'Momentum'}")
    print(f"  {'-'*12} {'-'*5} {'-'*7} {'-'*8} {'-'*14}")
    for ward in sorted(wards_list, key=lambda w: -ward_velocity[w]["trailing_12m"]):
        v = ward_velocity[ward]
        yoy = f"{v['yoy_change_pct']:+.1f}%" if v['yoy_change_pct'] is not None else "n/a"
        print(f"  {ward:<12} {v['trailing_12m']:>5} {v['rate_per_month_12m']:>7.1f} {yoy:>8} {v['momentum']}")

    # ===================================================================
    # SAVE STATS
    # ===================================================================
    stats = {
        "total_permits": len(permits),
        "hotel_ryokan_count": len(hotel_ryokan),
        "simple_lodging_count": len(simple_lodging),
        "permit_date_range": f"{int(permits['permit_year'].min())}-{int(permits['permit_year'].max())}",
        "permits_scenic_pct": pct(int(permits["in_scenic"].sum()), len(permits)),
        "permits_commercial_pct": pct(int((permits["zone_class"] == "commercial").sum()), len(permits)),
        "hotel_ryokan_scenic_pct": pct(int(hotel_ryokan["in_scenic"].sum()), len(hotel_ryokan)),
        "hotel_ryokan_commercial_pct": pct(int((hotel_ryokan["zone_class"] == "commercial").sum()), len(hotel_ryokan)),
        "simple_lodging_scenic_pct": pct(int(simple_lodging["in_scenic"].sum()), len(simple_lodging)),
        "simple_lodging_commercial_pct": pct(int((simple_lodging["zone_class"] == "commercial").sum()), len(simple_lodging)),
        "simple_lodging_pre2018": sl_pre2018,
        "simple_lodging_post2018": sl_post2018,
        "permits_2010s": len(permits[(permits["permit_year"] >= 2010) & (permits["permit_year"] < 2020)]),
        "permits_2020s": len(permits[permits["permit_year"] >= 2020]),
        "permit_velocity": {
            "computed_at": today.isoformat(timespec="seconds"),
            "city": city_velocity,
            "by_ward": ward_velocity,
        },
    }

    with open(OUTPUT_PATH, "w", encoding="utf-8") as f:
        json.dump(stats, f, indent=2)

    print(f"\n\nStats saved to {OUTPUT_PATH}")
    print("=" * 70)


if __name__ == "__main__":
    main()
