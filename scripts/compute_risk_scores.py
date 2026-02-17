"""
Compute per-facility risk scores based on regulatory, competitive,
and spatial factors.

Five sub-scores (0-1), weighted into a composite 0-100 risk score:
1. Regulatory friction (0.30) — zone class + scenic overlay
2. Competitive pressure (0.20) — facilities within 250m
3. Recency (0.15) — newer = higher risk
4. Ward pressure (0.20) — ward composite score from signals
5. Type vulnerability (0.15) — regulatory exposure by type
"""

import json
import os
import re
import sys
import geopandas as gpd
import numpy as np
import pandas as pd

sys.stdout.reconfigure(encoding="utf-8", line_buffering=True)

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PERMITS_PATH = os.path.join(BASE_DIR, "data", "hotel_permits_enriched.geojson")
MINPAKU_PATH = os.path.join(BASE_DIR, "data", "minpaku_enriched.geojson")
HOTELS_PATH = os.path.join(BASE_DIR, "data", "hotels_enriched.geojson")
SIGNALS_PATH = os.path.join(BASE_DIR, "data", "strategic_signals.json")
OUTPUT_GEOJSON = os.path.join(BASE_DIR, "data", "risk_scores.geojson")
OUTPUT_JSON = os.path.join(BASE_DIR, "data", "risk_scores.json")

METRIC_CRS = "EPSG:6674"  # JGD2011 Japan zone 6 — meters
CURRENT_YEAR = 2026
NEIGHBOR_RADIUS = 250  # meters

# Regulatory friction lookup: (zone_class, in_scenic) -> score
FRICTION_MAP = {
    ("residential", True): 1.0,
    ("residential", False): 0.7,
    ("quasi-residential", True): 0.6,
    ("quasi-residential", False): 0.4,
    ("industrial", True): 0.5,
    ("industrial", False): 0.3,
    ("commercial", True): 0.2,
    ("commercial", False): 0.1,
    ("other", True): 0.5,
    ("other", False): 0.5,
}

# Type vulnerability scores
TYPE_SCORES = {
    "simple_lodging": 0.7,
    "hotel_ryokan": 0.3,
    "minpaku": 0.8,
    "hotel": 0.2,
    "ryokan": 0.3,
    "ryokan/guesthouse": 0.4,
    "hostel": 0.5,
}


def extract_ward(addr):
    match = re.search(r"(北|上京|左京|中京|東山|山科|下京|南|右京|西京|伏見)区", str(addr))
    return match.group(0) if match else ""


def recency_score(year):
    """Newer facilities = higher risk (less established)."""
    if year is None or np.isnan(year):
        return 0.5  # unknown age
    age = CURRENT_YEAR - year
    if age <= 2:
        return 1.0
    if age <= 5:
        return 0.7
    if age <= 10:
        return 0.4
    return 0.1


def main():
    print("=" * 70)
    print("COMPUTE FACILITY RISK SCORES")
    print("=" * 70)

    # Load datasets
    permits = gpd.read_file(PERMITS_PATH)
    minpaku = gpd.read_file(MINPAKU_PATH)
    hotels = gpd.read_file(HOTELS_PATH)

    with open(SIGNALS_PATH, "r", encoding="utf-8") as f:
        signals = json.load(f)

    print(f"  Permits: {len(permits)}, Minpaku: {len(minpaku)}, Hotels: {len(hotels)}")

    # --- Build unified facility GeoDataFrame ---
    # Permits
    permit_rows = []
    for _, r in permits.iterrows():
        permit_rows.append({
            "name": r.get("name", ""),
            "ward": r.get("ward", ""),
            "source": "permit",
            "facility_type": r.get("type_en", "other"),
            "year": r.get("permit_year"),
            "in_scenic": bool(r.get("in_scenic", False)),
            "zone_class": r.get("zone_class", "other"),
            "geometry": r.geometry,
        })

    # Minpaku
    for _, r in minpaku.iterrows():
        ward = extract_ward(r.get("address", ""))
        permit_rows.append({
            "name": r.get("id", ""),
            "ward": ward,
            "source": "minpaku",
            "facility_type": "minpaku",
            "year": r.get("year"),
            "in_scenic": bool(r.get("in_scenic", False)),
            "zone_class": r.get("zone_class", "other"),
            "geometry": r.geometry,
        })

    # OSM hotels (no year, assign median risk for recency)
    for _, r in hotels.iterrows():
        permit_rows.append({
            "name": r.get("name", ""),
            "ward": r.get("ward", ""),
            "source": "osm_hotel",
            "facility_type": r.get("type", "hotel"),
            "year": None,
            "in_scenic": bool(r.get("in_scenic", False)),
            "zone_class": r.get("zone_class", "other"),
            "geometry": r.geometry,
        })

    facilities = gpd.GeoDataFrame(permit_rows, crs="EPSG:4326")
    print(f"  Unified facilities: {len(facilities)}")

    # --- Sub-score 1: Regulatory friction ---
    print("  Computing regulatory friction scores...")
    facilities["risk_friction"] = facilities.apply(
        lambda r: FRICTION_MAP.get((r["zone_class"], r["in_scenic"]), 0.5),
        axis=1
    )

    # --- Sub-score 2: Competitive pressure (250m neighbor count) ---
    print("  Computing competitive pressure (250m radius)...")
    fac_m = facilities.to_crs(METRIC_CRS)

    # Use spatial join: buffer each point by 250m, join against all points
    fac_buffered = fac_m.copy()
    fac_buffered["geometry"] = fac_m.geometry.buffer(NEIGHBOR_RADIUS)
    fac_points = fac_m[["geometry"]].copy()
    fac_points["_idx"] = range(len(fac_points))

    joined = gpd.sjoin(fac_buffered, fac_points, how="left", predicate="intersects")
    # Count neighbors per facility (subtract 1 to exclude self)
    neighbor_counts = joined.groupby(joined.index).size() - 1
    neighbor_counts = neighbor_counts.reindex(range(len(facilities)), fill_value=0)

    # Normalize: 0 neighbors = 0.0, 20+ = 1.0
    facilities["neighbors_250m"] = neighbor_counts.values
    facilities["risk_competition"] = np.clip(facilities["neighbors_250m"] / 20.0, 0, 1)

    print(f"    Mean neighbors: {facilities['neighbors_250m'].mean():.1f}")
    print(f"    Max neighbors: {facilities['neighbors_250m'].max()}")
    print(f"    Median: {facilities['neighbors_250m'].median():.0f}")

    # --- Sub-score 3: Recency ---
    print("  Computing recency scores...")
    facilities["risk_recency"] = facilities["year"].apply(recency_score)

    # --- Sub-score 4: Ward pressure ---
    print("  Computing ward pressure scores...")
    ward_scores = {}
    for ward, data in signals["wards"].items():
        ward_scores[ward] = data["composite_score"]

    facilities["risk_ward"] = facilities["ward"].map(ward_scores).fillna(0.5)

    # --- Sub-score 5: Type vulnerability ---
    print("  Computing type vulnerability scores...")
    facilities["risk_type"] = facilities["facility_type"].map(TYPE_SCORES).fillna(0.5)

    # --- Composite risk score ---
    facilities["risk_score"] = (
        0.30 * facilities["risk_friction"] +
        0.20 * facilities["risk_competition"] +
        0.15 * facilities["risk_recency"] +
        0.20 * facilities["risk_ward"] +
        0.15 * facilities["risk_type"]
    ) * 100

    facilities["risk_score"] = facilities["risk_score"].round(0).astype(int)
    facilities["risk_tier"] = pd.cut(
        facilities["risk_score"],
        bins=[-1, 39, 64, 100],
        labels=["low", "moderate", "high"]
    )

    # --- Print summary ---
    print(f"\n  Risk score distribution:")
    print(f"    Mean: {facilities['risk_score'].mean():.1f}")
    print(f"    Median: {facilities['risk_score'].median():.0f}")
    print(f"    Std: {facilities['risk_score'].std():.1f}")

    for tier in ["high", "moderate", "low"]:
        n = (facilities["risk_tier"] == tier).sum()
        print(f"    {tier}: {n} ({100*n/len(facilities):.1f}%)")

    print(f"\n  By facility type:")
    for t, group in facilities.groupby("facility_type"):
        print(f"    {t}: mean={group['risk_score'].mean():.1f}, n={len(group)}")

    print(f"\n  By ward:")
    for ward in sorted(facilities["ward"].unique()):
        if not ward:
            continue
        group = facilities[facilities["ward"] == ward]
        high_n = (group["risk_tier"] == "high").sum()
        print(f"    {ward}: mean={group['risk_score'].mean():.1f}, "
              f"high={high_n} ({100*high_n/len(group):.0f}%), n={len(group)}")

    # --- Save GeoJSON (back to EPSG:4326) ---
    output = facilities.copy()
    output = output.to_crs("EPSG:4326")

    # Select output columns
    out_cols = ["name", "ward", "source", "facility_type", "year",
                "in_scenic", "zone_class", "neighbors_250m",
                "risk_score", "risk_tier",
                "risk_friction", "risk_competition", "risk_recency",
                "risk_ward", "risk_type", "geometry"]
    output = output[out_cols]

    # Convert types for GeoJSON serialization
    output["risk_friction"] = output["risk_friction"].round(2)
    output["risk_competition"] = output["risk_competition"].round(2)
    output["risk_recency"] = output["risk_recency"].round(2)
    output["risk_ward"] = output["risk_ward"].round(3)
    output["risk_type"] = output["risk_type"].round(2)
    output["risk_tier"] = output["risk_tier"].astype(str)
    output["year"] = output["year"].astype("Int64")
    output["neighbors_250m"] = output["neighbors_250m"].astype(int)

    output.to_file(OUTPUT_GEOJSON, driver="GeoJSON")
    print(f"\n  Saved {len(output)} features to {OUTPUT_GEOJSON}")

    # --- Save JSON summary ---
    def top_factor(group):
        """Find which sub-score contributes most to risk in this group."""
        factors = {
            "friction": group["risk_friction"].mean(),
            "competition": group["risk_competition"].mean(),
            "recency": group["risk_recency"].mean(),
            "ward_pressure": group["risk_ward"].mean(),
            "type_vulnerability": group["risk_type"].mean(),
        }
        return max(factors, key=factors.get)

    ward_stats = {}
    for ward in sorted(facilities["ward"].unique()):
        if not ward:
            continue
        g = facilities[facilities["ward"] == ward]
        ward_stats[ward] = {
            "mean_risk": round(float(g["risk_score"].mean()), 1),
            "high_count": int((g["risk_tier"] == "high").sum()),
            "moderate_count": int((g["risk_tier"] == "moderate").sum()),
            "low_count": int((g["risk_tier"] == "low").sum()),
            "high_pct": round(100 * float((g["risk_tier"] == "high").mean()), 1),
            "top_factor": top_factor(g),
        }

    type_stats = {}
    for t, g in facilities.groupby("facility_type"):
        type_stats[t] = {
            "mean_risk": round(float(g["risk_score"].mean()), 1),
            "count": len(g),
        }

    summary = {
        "methodology": "Multi-factor risk scoring (v1). NOT survival analysis.",
        "weights": {
            "friction": 0.30, "competition": 0.20,
            "recency": 0.15, "ward_pressure": 0.20,
            "type_vulnerability": 0.15,
        },
        "city_summary": {
            "total_facilities": len(facilities),
            "mean_risk": round(float(facilities["risk_score"].mean()), 1),
            "high_risk_count": int((facilities["risk_tier"] == "high").sum()),
            "moderate_risk_count": int((facilities["risk_tier"] == "moderate").sum()),
            "low_risk_count": int((facilities["risk_tier"] == "low").sum()),
        },
        "by_ward": ward_stats,
        "by_type": type_stats,
    }

    with open(OUTPUT_JSON, "w", encoding="utf-8") as f:
        json.dump(summary, f, ensure_ascii=False, indent=2)

    print(f"  Saved summary to {OUTPUT_JSON}")
    print("=" * 70)


if __name__ == "__main__":
    main()
