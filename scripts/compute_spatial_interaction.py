"""
Compute tourism pull vs regulatory push for each facility.

Tourism Pull: inverse-distance-weighted sum of POIs within 2km.
Regulation Push: zone resistance × scenic multiplier.
Tension Index: pull × push — high = contested zone.

Updates risk_scores.geojson with pull/push/tension/position fields.
"""

import json
import os
import re
import sys
import geopandas as gpd
import numpy as np

sys.stdout.reconfigure(encoding="utf-8", line_buffering=True)

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RISK_GEOJSON = os.path.join(BASE_DIR, "data", "risk_scores.geojson")
POIS_PATH = os.path.join(BASE_DIR, "data", "tourism_pois.geojson")
OUTPUT_JSON = os.path.join(BASE_DIR, "data", "spatial_interaction.json")

METRIC_CRS = "EPSG:6674"
POI_RADIUS = 2000  # meters
DECAY_CONSTANT = 500  # meters — distance at which weight halves

# Zone resistance for push score
ZONE_RESISTANCE = {
    "residential": 0.9,
    "quasi-residential": 0.6,
    "industrial": 0.4,
    "commercial": 0.2,
    "other": 0.5,
}
SCENIC_MULTIPLIER = 1.3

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


def main():
    print("=" * 70)
    print("COMPUTE SPATIAL INTERACTION (PUSH-PULL)")
    print("=" * 70)

    # Load data
    facilities = gpd.read_file(RISK_GEOJSON)
    pois = gpd.read_file(POIS_PATH)

    print(f"  Facilities: {len(facilities)}")
    print(f"  Tourism POIs: {len(pois)}")

    # Reproject for meter distances
    fac_m = facilities.to_crs(METRIC_CRS)
    pois_m = pois.to_crs(METRIC_CRS)

    # --- Tourism Pull Score ---
    print("\n  Computing tourism pull scores (2km radius, distance-weighted)...")

    # Pre-filter: buffer each facility by 2km and find nearby POIs via spatial join
    fac_buffered = fac_m.copy()
    fac_buffered["geometry"] = fac_m.geometry.buffer(POI_RADIUS)

    pois_indexed = pois_m[["geometry", "poi_weight"]].copy()
    pois_indexed["poi_idx"] = range(len(pois_indexed))

    nearby = gpd.sjoin(fac_buffered, pois_indexed, how="left", predicate="intersects")

    # Compute distance-weighted pull for each facility
    raw_pulls = np.zeros(len(facilities))
    nearest_temple = np.full(len(facilities), np.inf)
    nearest_station = np.full(len(facilities), np.inf)

    # Group by facility index for batch processing
    print("  Processing distance-weighted sums...")
    for fac_idx, group in nearby.groupby(nearby.index):
        if group["poi_idx"].isna().all():
            continue

        fac_point = fac_m.geometry.iloc[fac_idx]
        total_pull = 0.0

        for _, poi_row in group.iterrows():
            if np.isnan(poi_row["poi_idx"]):
                continue
            poi_geom = pois_m.geometry.iloc[int(poi_row["poi_idx"])]
            dist = fac_point.distance(poi_geom)
            weight = poi_row["poi_weight"]
            pull = weight / (1 + dist / DECAY_CONSTANT)
            total_pull += pull

            # Track nearest temple/station
            poi_type = pois.iloc[int(poi_row["poi_idx"])]["poi_type"]
            if poi_type in ("temple", "shrine") and dist < nearest_temple[fac_idx]:
                nearest_temple[fac_idx] = dist
            if poi_type == "station" and dist < nearest_station[fac_idx]:
                nearest_station[fac_idx] = dist

        raw_pulls[fac_idx] = total_pull

    # Normalize pull to 0-1
    pull_max = raw_pulls.max()
    if pull_max > 0:
        pull_scores = raw_pulls / pull_max
    else:
        pull_scores = raw_pulls

    facilities["pull_score"] = np.round(pull_scores, 3)
    facilities["nearest_temple_m"] = np.where(nearest_temple == np.inf, -1, nearest_temple.astype(int))
    facilities["nearest_station_m"] = np.where(nearest_station == np.inf, -1, nearest_station.astype(int))

    print(f"    Pull score: mean={facilities['pull_score'].mean():.3f}, "
          f"median={facilities['pull_score'].median():.3f}, "
          f"max={facilities['pull_score'].max():.3f}")

    # --- Regulation Push Score ---
    print("\n  Computing regulation push scores...")
    push_scores = []
    for _, r in facilities.iterrows():
        resistance = ZONE_RESISTANCE.get(r["zone_class"], 0.5)
        multiplier = SCENIC_MULTIPLIER if r["in_scenic"] else 1.0
        push = min(resistance * multiplier, 1.0)
        push_scores.append(round(push, 2))

    facilities["push_score"] = push_scores

    print(f"    Push score: mean={facilities['push_score'].mean():.3f}, "
          f"median={facilities['push_score'].median():.3f}")

    # --- Tension Index ---
    facilities["tension_index"] = (facilities["pull_score"] * facilities["push_score"]).round(3)

    # --- Strategic Position ---
    def classify_position(pull, push):
        if pull >= 0.6 and push >= 0.6:
            return "contested"
        if pull >= 0.6 and push < 0.4:
            return "sweet_spot"
        if pull < 0.4 and push >= 0.6:
            return "regulatory_mismatch"
        return "peripheral"

    facilities["strategic_position"] = facilities.apply(
        lambda r: classify_position(r["pull_score"], r["push_score"]),
        axis=1
    )

    # --- Print summary ---
    print(f"\n  Tension index: mean={facilities['tension_index'].mean():.3f}, "
          f"median={facilities['tension_index'].median():.3f}")

    pos_counts = facilities["strategic_position"].value_counts()
    print(f"\n  Strategic positions:")
    for pos, count in pos_counts.items():
        print(f"    {pos}: {count} ({100*count/len(facilities):.1f}%)")

    print(f"\n  By ward:")
    for ward in WARDS:
        g = facilities[facilities["ward"] == ward]
        if len(g) == 0:
            continue
        contested = (g["strategic_position"] == "contested").sum()
        sweet = (g["strategic_position"] == "sweet_spot").sum()
        print(f"    {ward} ({WARD_EN[ward]}): pull={g['pull_score'].mean():.2f}, "
              f"push={g['push_score'].mean():.2f}, "
              f"tension={g['tension_index'].mean():.2f}, "
              f"contested={contested}, sweet_spot={sweet}")

    # --- Save updated GeoJSON ---
    facilities.to_file(RISK_GEOJSON, driver="GeoJSON")
    print(f"\n  Updated {RISK_GEOJSON} with pull/push/tension fields")

    # --- Save JSON summary ---
    ward_summary = {}
    for ward in WARDS:
        g = facilities[facilities["ward"] == ward]
        if len(g) == 0:
            continue
        pos_breakdown = dict(g["strategic_position"].value_counts())
        pos_breakdown = {k: int(v) for k, v in pos_breakdown.items()}
        ward_summary[ward] = {
            "name_en": WARD_EN[ward],
            "mean_pull": round(float(g["pull_score"].mean()), 3),
            "mean_push": round(float(g["push_score"].mean()), 3),
            "mean_tension": round(float(g["tension_index"].mean()), 3),
            "positions": pos_breakdown,
        }

    poi_summary = dict(pois["poi_type"].value_counts())
    poi_summary = {k: int(v) for k, v in poi_summary.items()}

    summary = {
        "city_summary": {
            "mean_pull": round(float(facilities["pull_score"].mean()), 3),
            "mean_push": round(float(facilities["push_score"].mean()), 3),
            "mean_tension": round(float(facilities["tension_index"].mean()), 3),
            "contested_count": int((facilities["strategic_position"] == "contested").sum()),
            "sweet_spot_count": int((facilities["strategic_position"] == "sweet_spot").sum()),
            "regulatory_mismatch_count": int((facilities["strategic_position"] == "regulatory_mismatch").sum()),
            "peripheral_count": int((facilities["strategic_position"] == "peripheral").sum()),
        },
        "by_ward": ward_summary,
        "poi_summary": poi_summary,
    }

    with open(OUTPUT_JSON, "w", encoding="utf-8") as f:
        json.dump(summary, f, ensure_ascii=False, indent=2)

    print(f"  Saved summary to {OUTPUT_JSON}")
    print("=" * 70)


if __name__ == "__main__":
    main()
