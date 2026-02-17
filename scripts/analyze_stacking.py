"""
Stacking analysis: identify pseudo-hotel buildings and compare to hotel proximity.

A "pseudo-hotel" is defined as a building with >=5 minpaku registrations
in a commercial zone inside a scenic district — effectively operating
at hotel scale through the minpaku registration channel.
"""

import json
import os
import sys
import re
import geopandas as gpd
import numpy as np

sys.stdout.reconfigure(line_buffering=True)

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BUILDINGS_PATH = os.path.join(BASE_DIR, "data", "minpaku_buildings.geojson")
HOTELS_PATH = os.path.join(BASE_DIR, "data", "hotels_enriched.geojson")
MINPAKU_PATH = os.path.join(BASE_DIR, "data", "minpaku_enriched.geojson")
OUTPUT_PATH = os.path.join(BASE_DIR, "data", "stacking_analysis.json")

METRIC_CRS = "EPSG:6674"

WARD_PATTERN = r'京都市(.+?区)'


def extract_ward(addr):
    match = re.search(WARD_PATTERN, str(addr))
    return match.group(1) if match else ""


def pct(count, total):
    return round(100 * count / total, 1) if total > 0 else 0


def main():
    buildings = gpd.read_file(BUILDINGS_PATH)
    hotels = gpd.read_file(HOTELS_PATH)
    minpaku = gpd.read_file(MINPAKU_PATH)

    buildings["ward"] = buildings["address"].apply(extract_ward)
    total_units = int(buildings["units"].sum())

    print("=" * 70)
    print("STACKING ANALYSIS & PSEUDO-HOTEL IDENTIFICATION")
    print("=" * 70)

    # ===================================================================
    # A. STACKING PROFILE
    # ===================================================================
    print("\n" + "=" * 70)
    print("A. STACKING DISTRIBUTION")
    print("=" * 70)

    bins = [(1, 1, "1 unit"), (2, 2, "2 units"), (3, 5, "3-5 units"),
            (6, 10, "6-10 units"), (11, 20, "11-20 units"), (21, 999, "20+ units")]

    print(f"\n  {'Category':<15} {'Buildings':>10} {'Units':>8} {'Unit share':>11}")
    print(f"  {'-'*15} {'-'*10} {'-'*8} {'-'*11}")

    for lo, hi, label in bins:
        mask = (buildings["units"] >= lo) & (buildings["units"] <= hi)
        b_count = int(mask.sum())
        u_count = int(buildings.loc[mask, "units"].sum())
        print(f"  {label:<15} {b_count:>10} {u_count:>8} {pct(u_count, total_units):>10.1f}%")

    # By zone class
    print(f"\n  Stacking (3+ units) by zone class:")
    stacking = buildings[buildings["units"] >= 3]
    print(f"  {'Zone class':<20} {'Buildings':>10} {'Units':>8} {'Avg units':>10}")
    print(f"  {'-'*20} {'-'*10} {'-'*8} {'-'*10}")

    for cls in ["commercial", "residential", "industrial", "other"]:
        mask = stacking["zone_class"] == cls
        b_count = int(mask.sum())
        u_count = int(stacking.loc[mask, "units"].sum())
        avg = round(u_count / b_count, 1) if b_count > 0 else 0
        print(f"  {cls:<20} {b_count:>10} {u_count:>8} {avg:>10.1f}")

    # Scenic split
    stacking_scenic = int(stacking["in_scenic"].sum())
    print(f"\n  Stacking (3+) in scenic zones: {stacking_scenic}/{len(stacking)} ({pct(stacking_scenic, len(stacking))}%)")

    # By ward
    print(f"\n  Stacking (3+) by ward:")
    print(f"  {'Ward':<12} {'3+ bldgs':>10} {'Total units':>12} {'Avg units':>10}")
    print(f"  {'-'*12} {'-'*10} {'-'*12} {'-'*10}")

    for ward in sorted(stacking["ward"].unique()):
        if not ward:
            continue
        w_mask = stacking["ward"] == ward
        b_count = int(w_mask.sum())
        u_count = int(stacking.loc[w_mask, "units"].sum())
        avg = round(u_count / b_count, 1) if b_count > 0 else 0
        print(f"  {ward:<12} {b_count:>10} {u_count:>12} {avg:>10.1f}")

    # ===================================================================
    # B. PROXIMITY TO HOTELS
    # ===================================================================
    print("\n" + "=" * 70)
    print("B. STACKING BUILDING PROXIMITY TO HOTELS")
    print("=" * 70)

    buildings_m = buildings.to_crs(METRIC_CRS)
    hotels_m = hotels.to_crs(METRIC_CRS)

    hotel_union = hotels_m.geometry.union_all()

    print("\n  Computing distances...")
    buildings_m["hotel_dist"] = buildings_m.geometry.apply(lambda g: g.distance(hotel_union))

    # Compare by stacking tier
    tiers = [
        ("1 unit", buildings_m["units"] == 1),
        ("2 units", buildings_m["units"] == 2),
        ("3-5 units", (buildings_m["units"] >= 3) & (buildings_m["units"] <= 5)),
        ("6-10 units", (buildings_m["units"] >= 6) & (buildings_m["units"] <= 10)),
        ("10+ units", buildings_m["units"] >= 10),
        ("20+ units", buildings_m["units"] >= 20),
    ]

    print(f"\n  {'Tier':<15} {'Count':>6} {'Mean dist':>10} {'Median dist':>12} {'Within 250m':>12}")
    print(f"  {'-'*15} {'-'*6} {'-'*10} {'-'*12} {'-'*12}")

    for label, mask in tiers:
        subset = buildings_m[mask]
        if len(subset) == 0:
            continue
        dists = subset["hotel_dist"]
        within_250 = int((dists <= 250).sum())
        print(f"  {label:<15} {len(subset):>6} {dists.mean():>9.0f}m {dists.median():>11.0f}m {pct(within_250, len(subset)):>10.1f}%")

    # ===================================================================
    # C. PSEUDO-HOTEL IDENTIFICATION
    # ===================================================================
    print("\n" + "=" * 70)
    print("C. PSEUDO-HOTEL BUILDINGS")
    print("=" * 70)
    print("  Definition: >=5 units AND commercial zone AND scenic district")

    pseudo = buildings[
        (buildings["units"] >= 5) &
        (buildings["zone_class"] == "commercial") &
        (buildings["in_scenic"] == True)
    ].sort_values("units", ascending=False)

    pseudo_units = int(pseudo["units"].sum())

    print(f"\n  Pseudo-hotels found: {len(pseudo)}")
    print(f"  Total units in pseudo-hotels: {pseudo_units}")
    print(f"  Share of all units: {pct(pseudo_units, total_units)}%")
    print(f"  Share of all buildings: {pct(len(pseudo), len(buildings))}%")

    # Get distances for pseudo-hotels
    pseudo_m = buildings_m.loc[pseudo.index]

    print(f"\n  {'Units':>5}  {'Ward':<12} {'Dist to hotel':>14}  Address")
    print(f"  {'-'*5}  {'-'*12} {'-'*14}  {'-'*40}")

    for idx, row in pseudo.iterrows():
        ward = row["ward"]
        units = int(row["units"])
        addr = str(row["address"])[:50]
        dist = int(pseudo_m.loc[idx, "hotel_dist"])
        print(f"  {units:>5}  {ward:<12} {dist:>13}m  {addr}")

    # ===================================================================
    # D. BROADER PSEUDO-HOTEL DEFINITION
    # ===================================================================
    print("\n" + "=" * 70)
    print("D. RELAXED PSEUDO-HOTEL (>=5 units, any zone in scenic)")
    print("=" * 70)

    pseudo_broad = buildings[
        (buildings["units"] >= 5) &
        (buildings["in_scenic"] == True)
    ].sort_values("units", ascending=False)

    broad_units = int(pseudo_broad["units"].sum())

    print(f"\n  Found: {len(pseudo_broad)} buildings, {broad_units} units ({pct(broad_units, total_units)}% of all)")
    print(f"  Zone breakdown:")
    for cls in ["commercial", "residential", "industrial", "other"]:
        count = int((pseudo_broad["zone_class"] == cls).sum())
        if count > 0:
            print(f"    {cls}: {count}")

    # ===================================================================
    # E. NON-SCENIC STACKING
    # ===================================================================
    print("\n" + "=" * 70)
    print("E. HIGH-STACKING OUTSIDE SCENIC ZONES")
    print("=" * 70)

    outside = buildings[
        (buildings["units"] >= 5) &
        (buildings["in_scenic"] == False)
    ].sort_values("units", ascending=False)

    outside_units = int(outside["units"].sum())
    print(f"\n  Found: {len(outside)} buildings, {outside_units} units")

    if len(outside) > 0:
        print(f"\n  {'Units':>5}  {'Zone':<15} {'Ward':<12} Address")
        print(f"  {'-'*5}  {'-'*15} {'-'*12} {'-'*40}")
        for idx, row in outside.iterrows():
            print(f"  {int(row['units']):>5}  {row['zone_class']:<15} {row['ward']:<12} {str(row['address'])[:45]}")

    # ===================================================================
    # SAVE STATS
    # ===================================================================
    stats = {
        "total_buildings": len(buildings),
        "total_units": total_units,
        "stacking_3plus_buildings": int((buildings["units"] >= 3).sum()),
        "stacking_3plus_units": int(buildings.loc[buildings["units"] >= 3, "units"].sum()),
        "stacking_5plus_buildings": int((buildings["units"] >= 5).sum()),
        "stacking_5plus_units": int(buildings.loc[buildings["units"] >= 5, "units"].sum()),
        "stacking_10plus_buildings": int((buildings["units"] >= 10).sum()),
        "stacking_10plus_units": int(buildings.loc[buildings["units"] >= 10, "units"].sum()),
        "pseudo_hotel_count": len(pseudo),
        "pseudo_hotel_units": pseudo_units,
        "pseudo_hotel_unit_share_pct": pct(pseudo_units, total_units),
        "pseudo_hotel_building_share_pct": pct(len(pseudo), len(buildings)),
        "stacking_3plus_scenic_pct": pct(stacking_scenic, len(stacking)),
        "single_unit_hotel_dist_median_m": round(float(buildings_m.loc[buildings_m["units"] == 1, "hotel_dist"].median())),
        "stacking_10plus_hotel_dist_median_m": round(float(buildings_m.loc[buildings_m["units"] >= 10, "hotel_dist"].median())) if (buildings_m["units"] >= 10).any() else None,
    }

    with open(OUTPUT_PATH, "w", encoding="utf-8") as f:
        json.dump(stats, f, indent=2)

    print(f"\n\nStats saved to {OUTPUT_PATH}")
    print("=" * 70)


if __name__ == "__main__":
    main()
