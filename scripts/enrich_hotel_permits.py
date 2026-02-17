"""
Spatially enrich hotel permit data with scenic district and zoning classifications.

Same pipeline as enrich_hotels.py:
- Point-in-polygon join against scenic districts (keikan.geojson)
- Point-in-polygon join against zoning polygons (youto_chiiki.geojson)
"""

import os
import sys
import geopandas as gpd

sys.stdout.reconfigure(line_buffering=True)

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PERMITS_PATH = os.path.join(BASE_DIR, "data", "hotel_permits.geojson")
SCENIC_PATH = os.path.join(BASE_DIR, "data", "keikan.geojson")
ZONING_PATH = os.path.join(BASE_DIR, "data", "youto_chiiki.geojson")
OUTPUT_PATH = os.path.join(BASE_DIR, "data", "hotel_permits_enriched.geojson")

# Zone class mapping (same as all other pipelines)
ZONE_CLASSES = {
    1: "residential", 2: "residential", 3: "residential",
    4: "residential", 5: "residential", 6: "residential",
    7: "quasi-residential",
    8: "commercial", 9: "commercial",
    10: "industrial", 11: "industrial", 12: "industrial",
}


def main():
    permits = gpd.read_file(PERMITS_PATH)
    scenic = gpd.read_file(SCENIC_PATH)
    zoning = gpd.read_file(ZONING_PATH)

    print(f"Loaded {len(permits)} permits, {len(scenic)} scenic polygons, {len(zoning)} zoning polygons")

    # Ensure CRS alignment
    permits = permits.set_crs("EPSG:4326", allow_override=True)
    scenic = scenic.to_crs("EPSG:4326")
    zoning = zoning.to_crs("EPSG:4326")

    # --- Scenic district join ---
    scenic_join = gpd.sjoin(permits, scenic, how="left", predicate="within")
    scenic_join = scenic_join[~scenic_join.index.duplicated(keep="first")]

    # Determine scenic type column
    scenic_type_col = None
    for col in ["A35d_005", "A35e_005", "A35f_005"]:
        if col in scenic_join.columns:
            scenic_type_col = col
            break

    permits["in_scenic"] = scenic_join["index_right"].notna()
    if scenic_type_col:
        permits["scenic_type"] = scenic_join[scenic_type_col].fillna("")
    else:
        permits["scenic_type"] = ""

    scenic_count = int(permits["in_scenic"].sum())
    print(f"Scenic district: {scenic_count}/{len(permits)} ({100*scenic_count//len(permits)}%)")

    # --- Zoning join ---
    zoning_join = gpd.sjoin(permits, zoning, how="left", predicate="within")
    zoning_join = zoning_join[~zoning_join.index.duplicated(keep="first")]

    permits["zone_code"] = zoning_join["A29_004"].fillna(0).astype(int)
    permits["zone_name"] = zoning_join["A29_005"].fillna("")

    # Classify zones
    permits["zone_class"] = permits["zone_code"].map(ZONE_CLASSES).fillna("other")

    # Print zoning distribution
    print("\nZoning distribution:")
    for cls, count in permits["zone_class"].value_counts().items():
        print(f"  {cls}: {count} ({100*count//len(permits)}%)")

    # --- Save enriched GeoJSON ---
    output_cols = ["name", "ward", "address", "operator", "type", "type_en",
                   "permit_date", "permit_year", "geocode_level",
                   "in_scenic", "scenic_type", "zone_code", "zone_name",
                   "zone_class", "geometry"]
    output = permits[[c for c in output_cols if c in permits.columns]]

    # Convert types for JSON
    output["in_scenic"] = output["in_scenic"].astype(bool)
    output["zone_code"] = output["zone_code"].astype(int)

    output.to_file(OUTPUT_PATH, driver="GeoJSON")
    print(f"\nWritten {len(output)} enriched features to {OUTPUT_PATH}")

    # Summary by type
    print("\nBy accommodation type:")
    for t, group in permits.groupby("type_en"):
        scenic_pct = 100 * group["in_scenic"].sum() / len(group)
        comm_pct = 100 * (group["zone_class"] == "commercial").sum() / len(group)
        res_pct = 100 * (group["zone_class"] == "residential").sum() / len(group)
        print(f"  {t}: {len(group)} total, {scenic_pct:.0f}% scenic, {comm_pct:.0f}% commercial, {res_pct:.0f}% residential")


if __name__ == "__main__":
    main()
