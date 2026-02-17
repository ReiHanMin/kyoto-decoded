"""
Comparative spatial analysis: Hotels/Ryokan vs Minpaku.

Compares spatial distributions across scenic districts, zoning,
proximity, and ward-level density.
"""

import json
import os
import sys
import geopandas as gpd
import pandas as pd
import numpy as np

sys.stdout.reconfigure(line_buffering=True)

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HOTELS_PATH = os.path.join(BASE_DIR, "data", "hotels_enriched.geojson")
MINPAKU_PATH = os.path.join(BASE_DIR, "data", "minpaku_enriched.geojson")
BUILDINGS_PATH = os.path.join(BASE_DIR, "data", "minpaku_buildings.geojson")
OUTPUT_PATH = os.path.join(BASE_DIR, "data", "comparison_stats.json")

# EPSG:6674 for meter-accurate distance (JGD2011 Japan zone 6)
METRIC_CRS = "EPSG:6674"

# Ward extraction from Japanese addresses
WARD_PATTERN = r'京都市(.+?区)'


def extract_ward_from_address(addr):
    """Extract ward name from Japanese address."""
    import re
    match = re.search(WARD_PATTERN, str(addr))
    return match.group(1) if match else ""


def pct(count, total):
    return round(100 * count / total, 1) if total > 0 else 0


def main():
    hotels = gpd.read_file(HOTELS_PATH)
    minpaku = gpd.read_file(MINPAKU_PATH)
    buildings = gpd.read_file(BUILDINGS_PATH)

    print("=" * 70)
    print("COMPARATIVE ANALYSIS: Hotels/Ryokan vs Minpaku")
    print("=" * 70)

    print(f"\nDataset sizes:")
    print(f"  Hotels/Ryokan/Hostels: {len(hotels)}")
    print(f"  Minpaku units: {len(minpaku)}")
    print(f"  Minpaku buildings: {len(buildings)}")

    # ===================================================================
    # A. SCENIC ZONE COMPARISON
    # ===================================================================
    print("\n" + "=" * 70)
    print("A. SCENIC ZONE COMPARISON")
    print("=" * 70)

    h_scenic = int(hotels["in_scenic"].sum())
    m_scenic = int(minpaku["in_scenic"].sum())
    b_scenic = int(buildings["in_scenic"].sum())

    print(f"\n  Hotels in scenic zones:    {h_scenic}/{len(hotels)} ({pct(h_scenic, len(hotels))}%)")
    print(f"  Minpaku units in scenic:   {m_scenic}/{len(minpaku)} ({pct(m_scenic, len(minpaku))}%)")
    print(f"  Minpaku bldgs in scenic:   {b_scenic}/{len(buildings)} ({pct(b_scenic, len(buildings))}%)")
    print(f"  Gap: Hotels are {pct(h_scenic, len(hotels)) - pct(m_scenic, len(minpaku)):+.1f}pp more scenic-concentrated")

    # Scenic type breakdown
    print("\n  By scenic district type:")
    print(f"  {'Type':<30} {'Hotels':>8} {'Minpaku':>8}")
    print(f"  {'-'*30} {'-'*8} {'-'*8}")

    all_types = set(hotels["scenic_type"].unique()) | set(minpaku["scenic_type"].unique())
    for st in sorted(all_types):
        if not st:
            continue
        h_count = int((hotels["scenic_type"] == st).sum())
        m_count = int((minpaku["scenic_type"] == st).sum())
        print(f"  {st:<30} {h_count:>8} {m_count:>8}")

    # ===================================================================
    # B. ZONING COMPARISON
    # ===================================================================
    print("\n" + "=" * 70)
    print("B. ZONING COMPARISON")
    print("=" * 70)

    print(f"\n  {'Zone class':<20} {'Hotels':>8} {'H %':>6} {'Minpaku':>8} {'M %':>6}")
    print(f"  {'-'*20} {'-'*8} {'-'*6} {'-'*8} {'-'*6}")

    for cls in ["commercial", "residential", "industrial", "quasi-residential", "other"]:
        h_count = int((hotels["zone_class"] == cls).sum())
        m_count = int((minpaku["zone_class"] == cls).sum())
        print(f"  {cls:<20} {h_count:>8} {pct(h_count, len(hotels)):>5.1f}% {m_count:>8} {pct(m_count, len(minpaku)):>5.1f}%")

    # Cross: commercial + scenic
    h_comm_scenic = int(((hotels["zone_class"] == "commercial") & hotels["in_scenic"]).sum())
    m_comm_scenic = int(((minpaku["zone_class"] == "commercial") & minpaku["in_scenic"]).sum())
    print(f"\n  Commercial + Scenic (sweet spot):")
    print(f"    Hotels:  {h_comm_scenic}/{len(hotels)} ({pct(h_comm_scenic, len(hotels))}%)")
    print(f"    Minpaku: {m_comm_scenic}/{len(minpaku)} ({pct(m_comm_scenic, len(minpaku))}%)")

    # Cross: residential + scenic (friction zone)
    h_res_scenic = int(((hotels["zone_class"] == "residential") & hotels["in_scenic"]).sum())
    m_res_scenic = int(((minpaku["zone_class"] == "residential") & minpaku["in_scenic"]).sum())
    print(f"\n  Residential + Scenic (friction zone):")
    print(f"    Hotels:  {h_res_scenic}/{len(hotels)} ({pct(h_res_scenic, len(hotels))}%)")
    print(f"    Minpaku: {m_res_scenic}/{len(minpaku)} ({pct(m_res_scenic, len(minpaku))}%)")

    # ===================================================================
    # C. DISTANCE ANALYSIS
    # ===================================================================
    print("\n" + "=" * 70)
    print("C. PROXIMITY ANALYSIS")
    print("=" * 70)

    # Reproject for meter distances
    hotels_m = hotels.to_crs(METRIC_CRS)
    buildings_m = buildings.to_crs(METRIC_CRS)

    # For each minpaku building, find nearest hotel
    print("\n  Computing nearest-hotel distances for each minpaku building...")
    from shapely.ops import nearest_points

    hotel_union = hotels_m.geometry.unary_union

    minpaku_to_hotel = []
    for idx, row in buildings_m.iterrows():
        dist = row.geometry.distance(hotel_union)
        minpaku_to_hotel.append(dist)

    minpaku_to_hotel = np.array(minpaku_to_hotel)

    print(f"\n  Minpaku → nearest hotel distance:")
    print(f"    Mean:   {np.mean(minpaku_to_hotel):.0f} m")
    print(f"    Median: {np.median(minpaku_to_hotel):.0f} m")
    print(f"    P25:    {np.percentile(minpaku_to_hotel, 25):.0f} m")
    print(f"    P75:    {np.percentile(minpaku_to_hotel, 75):.0f} m")
    print(f"    P90:    {np.percentile(minpaku_to_hotel, 90):.0f} m")
    print(f"    Max:    {np.max(minpaku_to_hotel):.0f} m")

    # Thresholds
    for thresh in [100, 250, 500, 1000]:
        count = int((minpaku_to_hotel <= thresh).sum())
        print(f"    Within {thresh}m: {count}/{len(buildings)} ({pct(count, len(buildings))}%)")

    # For each hotel, find nearest minpaku
    print("\n  Computing nearest-minpaku distances for each hotel...")
    minpaku_union = buildings_m.geometry.unary_union

    hotel_to_minpaku = []
    for idx, row in hotels_m.iterrows():
        dist = row.geometry.distance(minpaku_union)
        hotel_to_minpaku.append(dist)

    hotel_to_minpaku = np.array(hotel_to_minpaku)

    print(f"\n  Hotel → nearest minpaku distance:")
    print(f"    Mean:   {np.mean(hotel_to_minpaku):.0f} m")
    print(f"    Median: {np.median(hotel_to_minpaku):.0f} m")
    print(f"    P25:    {np.percentile(hotel_to_minpaku, 25):.0f} m")
    print(f"    P75:    {np.percentile(hotel_to_minpaku, 75):.0f} m")
    print(f"    P90:    {np.percentile(hotel_to_minpaku, 90):.0f} m")
    print(f"    Max:    {np.max(hotel_to_minpaku):.0f} m")

    for thresh in [100, 250, 500, 1000]:
        count = int((hotel_to_minpaku <= thresh).sum())
        print(f"    Within {thresh}m: {count}/{len(hotels)} ({pct(count, len(hotels))}%)")

    # ===================================================================
    # D. WARD-LEVEL DENSITY
    # ===================================================================
    print("\n" + "=" * 70)
    print("D. WARD-LEVEL DENSITY")
    print("=" * 70)

    # Extract wards from minpaku addresses
    minpaku["ward"] = minpaku["address"].apply(extract_ward_from_address)
    buildings["ward"] = buildings["address"].apply(extract_ward_from_address)

    # Hotel wards (already extracted, but may need re-extraction from name/addr)
    if "ward" not in hotels.columns or hotels["ward"].isna().all():
        hotels["ward"] = hotels["addr"].apply(lambda x: "")

    all_wards = sorted(set(minpaku["ward"].unique()) | set(hotels["ward"].unique()))
    all_wards = [w for w in all_wards if w]

    print(f"\n  {'Ward':<12} {'Hotels':>8} {'Minpaku':>8} {'Bldgs':>8} {'Ratio M/H':>10}")
    print(f"  {'-'*12} {'-'*8} {'-'*8} {'-'*8} {'-'*10}")

    for ward in all_wards:
        h_count = int((hotels["ward"] == ward).sum())
        m_count = int((minpaku["ward"] == ward).sum())
        b_count = int((buildings["ward"] == ward).sum())
        ratio = f"{m_count/h_count:.1f}" if h_count > 0 else "inf"
        print(f"  {ward:<12} {h_count:>8} {m_count:>8} {b_count:>8} {ratio:>10}")

    # ===================================================================
    # E. ACCOMMODATION TYPE ANALYSIS
    # ===================================================================
    print("\n" + "=" * 70)
    print("E. ACCOMMODATION TYPE BREAKDOWN")
    print("=" * 70)

    print(f"\n  {'Type':<20} {'Count':>6} {'Scenic%':>8} {'Commercial%':>12} {'Residential%':>13}")
    print(f"  {'-'*20} {'-'*6} {'-'*8} {'-'*12} {'-'*13}")

    for t, group in hotels.groupby("type"):
        count = len(group)
        scenic = pct(int(group["in_scenic"].sum()), count)
        comm = pct(int((group["zone_class"] == "commercial").sum()), count)
        res = pct(int((group["zone_class"] == "residential").sum()), count)
        print(f"  {t:<20} {count:>6} {scenic:>7.1f}% {comm:>11.1f}% {res:>12.1f}%")

    # Add minpaku as comparison row
    m_scenic = pct(int(minpaku["in_scenic"].sum()), len(minpaku))
    m_comm = pct(int((minpaku["zone_class"] == "commercial").sum()), len(minpaku))
    m_res = pct(int((minpaku["zone_class"] == "residential").sum()), len(minpaku))
    print(f"  {'MINPAKU':<20} {len(minpaku):>6} {m_scenic:>7.1f}% {m_comm:>11.1f}% {m_res:>12.1f}%")

    # ===================================================================
    # SAVE STATS
    # ===================================================================
    stats = {
        "hotels_total": len(hotels),
        "minpaku_units": len(minpaku),
        "minpaku_buildings": len(buildings),
        "hotels_scenic_pct": pct(int(hotels["in_scenic"].sum()), len(hotels)),
        "minpaku_scenic_pct": pct(int(minpaku["in_scenic"].sum()), len(minpaku)),
        "hotels_commercial_pct": pct(int((hotels["zone_class"] == "commercial").sum()), len(hotels)),
        "minpaku_commercial_pct": pct(int((minpaku["zone_class"] == "commercial").sum()), len(minpaku)),
        "hotels_residential_pct": pct(int((hotels["zone_class"] == "residential").sum()), len(hotels)),
        "minpaku_residential_pct": pct(int((minpaku["zone_class"] == "residential").sum()), len(minpaku)),
        "hotels_comm_scenic_pct": pct(h_comm_scenic, len(hotels)),
        "minpaku_comm_scenic_pct": pct(m_comm_scenic, len(minpaku)),
        "hotels_res_scenic_pct": pct(h_res_scenic, len(hotels)),
        "minpaku_res_scenic_pct": pct(m_res_scenic, len(minpaku)),
        "minpaku_to_hotel_mean_m": round(float(np.mean(minpaku_to_hotel))),
        "minpaku_to_hotel_median_m": round(float(np.median(minpaku_to_hotel))),
        "hotel_to_minpaku_mean_m": round(float(np.mean(hotel_to_minpaku))),
        "hotel_to_minpaku_median_m": round(float(np.median(hotel_to_minpaku))),
        "minpaku_within_250m_of_hotel_pct": pct(int((minpaku_to_hotel <= 250).sum()), len(buildings)),
        "hotels_within_250m_of_minpaku_pct": pct(int((hotel_to_minpaku <= 250).sum()), len(hotels)),
    }

    with open(OUTPUT_PATH, "w", encoding="utf-8") as f:
        json.dump(stats, f, indent=2)

    print(f"\n\nStats saved to {OUTPUT_PATH}")
    print("=" * 70)


if __name__ == "__main__":
    main()
