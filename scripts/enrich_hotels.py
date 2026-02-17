"""
Spatially enrich hotel/ryokan data with scenic district and zoning classifications.

Same pipeline as minpaku enrichment:
- Point-in-polygon join against scenic districts (keikan.geojson)
- Point-in-polygon join against zoning polygons (youto_chiiki.geojson)
"""

import json
import os
import sys
import geopandas as gpd
import pandas as pd

sys.stdout.reconfigure(line_buffering=True)

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HOTELS_PATH = os.path.join(BASE_DIR, "data", "hotels.geojson")
SCENIC_PATH = os.path.join(BASE_DIR, "data", "keikan.geojson")
ZONING_PATH = os.path.join(BASE_DIR, "data", "youto_chiiki.geojson")
OUTPUT_PATH = os.path.join(BASE_DIR, "data", "hotels_enriched.geojson")

# Zone class mapping (same as minpaku pipeline)
ZONE_CLASSES = {
    1: "residential", 2: "residential", 3: "residential",
    4: "residential", 5: "residential", 6: "residential",
    7: "quasi-residential",
    8: "commercial", 9: "commercial",
    10: "industrial", 11: "industrial", 12: "industrial",
}


def main():
    # Load data
    hotels = gpd.read_file(HOTELS_PATH)
    scenic = gpd.read_file(SCENIC_PATH)
    zoning = gpd.read_file(ZONING_PATH)

    print(f"Loaded {len(hotels)} hotels, {len(scenic)} scenic polygons, {len(zoning)} zoning polygons")

    # Ensure CRS alignment
    hotels = hotels.set_crs("EPSG:4326", allow_override=True)
    scenic = scenic.to_crs("EPSG:4326")
    zoning = zoning.to_crs("EPSG:4326")

    # --- Scenic district join ---
    scenic_join = gpd.sjoin(hotels, scenic, how="left", predicate="within")
    # Deduplicate: keep first match per hotel
    scenic_join = scenic_join[~scenic_join.index.duplicated(keep="first")]

    # Determine scenic type column (varies by sub-dataset)
    scenic_type_col = None
    for col in ["A35d_005", "A35e_005", "A35f_005"]:
        if col in scenic_join.columns:
            scenic_type_col = col
            break

    hotels["in_scenic"] = scenic_join["index_right"].notna()
    if scenic_type_col:
        hotels["scenic_type"] = scenic_join[scenic_type_col].fillna("")
    else:
        hotels["scenic_type"] = ""

    scenic_count = int(hotels["in_scenic"].sum())
    print(f"Scenic district: {scenic_count}/{len(hotels)} ({100*scenic_count//len(hotels)}%)")

    # --- Zoning join ---
    zoning_join = gpd.sjoin(hotels, zoning, how="left", predicate="within")
    # Deduplicate: keep first match per hotel
    zoning_join = zoning_join[~zoning_join.index.duplicated(keep="first")]

    hotels["zone_code"] = zoning_join["A29_004"].fillna(0).astype(int)
    hotels["zone_name"] = zoning_join["A29_005"].fillna("")

    # Classify zones
    hotels["zone_class"] = hotels["zone_code"].map(ZONE_CLASSES).fillna("other")

    # Print zoning distribution
    print("\nZoning distribution:")
    for cls, count in hotels["zone_class"].value_counts().items():
        print(f"  {cls}: {count} ({100*count//len(hotels)}%)")

    # --- Ward extraction from address or coordinates ---
    # Extract ward from addr field if it contains Japanese ward names
    def extract_ward(addr):
        import re
        match = re.search(r'(北|上京|左京|中京|東山|山科|下京|南|右京|西京|伏見)区?', str(addr))
        if match:
            ward = match.group(1)
            if not ward.endswith("区"):
                ward += "区"
            return ward
        return ""

    hotels["ward"] = hotels["addr"].apply(extract_ward)

    # --- Save enriched GeoJSON ---
    # Select output columns
    output_cols = ["osm_id", "name", "name_en", "type", "osm_tourism",
                   "rooms", "stars", "addr", "phone", "website", "source",
                   "in_scenic", "scenic_type", "zone_code", "zone_name",
                   "zone_class", "ward", "geometry"]
    output = hotels[[c for c in output_cols if c in hotels.columns]]

    # Convert boolean to Python bool for JSON
    output["in_scenic"] = output["in_scenic"].astype(bool)
    output["zone_code"] = output["zone_code"].astype(int)

    output.to_file(OUTPUT_PATH, driver="GeoJSON")
    print(f"\nWritten {len(output)} enriched features to {OUTPUT_PATH}")

    # Summary by type
    print("\nBy accommodation type:")
    for t, group in hotels.groupby("type"):
        scenic_pct = 100 * group["in_scenic"].sum() / len(group)
        comm_pct = 100 * (group["zone_class"] == "commercial").sum() / len(group)
        print(f"  {t}: {len(group)} total, {scenic_pct:.0f}% scenic, {comm_pct:.0f}% commercial")


if __name__ == "__main__":
    main()
