"""
Fetch Kyoto ward (区) boundary polygons from OpenStreetMap via Overpass API,
then enrich with strategic signals, risk, and interaction data for choropleth.

Output: data/ward_boundaries.geojson — 11 ward polygons with composite scores.
"""

import json
import os
import sys
import requests

sys.stdout.reconfigure(encoding="utf-8", line_buffering=True)

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SIGNALS_PATH = os.path.join(BASE_DIR, "data", "strategic_signals.json")
RISK_PATH = os.path.join(BASE_DIR, "data", "risk_scores.json")
INTERACTION_PATH = os.path.join(BASE_DIR, "data", "spatial_interaction.json")
OUTPUT_PATH = os.path.join(BASE_DIR, "data", "ward_boundaries.geojson")

OVERPASS_URL = "https://overpass-api.de/api/interpreter"

# Kyoto wards are admin_level=8 within Kyoto City (admin_level=7)
OVERPASS_QUERY = """
[out:json][timeout:120];
area["name"="京都市"]["admin_level"="7"]->.city;
rel(area.city)["admin_level"="8"]["boundary"="administrative"];
out geom;
"""

WARD_EN = {
    "上京区": "Kamigyo", "下京区": "Shimogyo", "中京区": "Nakagyo",
    "伏見区": "Fushimi", "北区": "Kita", "南区": "Minami",
    "右京区": "Ukyo", "山科区": "Yamashina", "左京区": "Sakyo",
    "東山区": "Higashiyama", "西京区": "Nishikyo",
}

# The 11 wards we track
WARDS = set(WARD_EN.keys())


def build_polygon(members):
    """Build a polygon from relation members (outer ways)."""
    # Collect all outer ways
    outer_ways = []
    for member in members:
        if member.get("role") == "outer" and member.get("type") == "way":
            coords = [(n["lon"], n["lat"]) for n in member.get("geometry", [])]
            if len(coords) >= 3:
                outer_ways.append(coords)

    if not outer_ways:
        return None

    # Try to merge ways into closed rings
    rings = merge_ways(outer_ways)
    if not rings:
        return None

    if len(rings) == 1:
        return {"type": "Polygon", "coordinates": [rings[0]]}
    else:
        return {"type": "MultiPolygon", "coordinates": [[ring] for ring in rings]}


def merge_ways(ways):
    """Merge ordered ways into closed rings."""
    if not ways:
        return []

    rings = []
    remaining = list(ways)

    while remaining:
        current = list(remaining.pop(0))
        changed = True

        while changed:
            changed = False
            for i, way in enumerate(remaining):
                # Try to append way to current ring
                if coords_close(current[-1], way[0]):
                    current.extend(way[1:])
                    remaining.pop(i)
                    changed = True
                    break
                elif coords_close(current[-1], way[-1]):
                    current.extend(reversed(way[:-1]))
                    remaining.pop(i)
                    changed = True
                    break
                elif coords_close(current[0], way[-1]):
                    current = list(way[:-1]) + current
                    remaining.pop(i)
                    changed = True
                    break
                elif coords_close(current[0], way[0]):
                    current = list(reversed(way[1:])) + current
                    remaining.pop(i)
                    changed = True
                    break

        # Close the ring if not already closed
        if not coords_close(current[0], current[-1]):
            current.append(current[0])

        rings.append(current)

    return rings


def coords_close(a, b, tol=1e-6):
    """Check if two coordinates are approximately equal."""
    return abs(a[0] - b[0]) < tol and abs(a[1] - b[1]) < tol


def main():
    print("=" * 70)
    print("FETCH WARD BOUNDARIES FROM OVERPASS API")
    print("=" * 70)

    # Load enrichment data
    with open(SIGNALS_PATH, "r", encoding="utf-8") as f:
        signals = json.load(f)

    with open(RISK_PATH, "r", encoding="utf-8") as f:
        risk = json.load(f)

    with open(INTERACTION_PATH, "r", encoding="utf-8") as f:
        interaction = json.load(f)

    # Fetch ward boundaries
    print("  Querying Overpass API for ward boundaries...")
    resp = requests.post(OVERPASS_URL, data={"data": OVERPASS_QUERY}, timeout=120)
    resp.raise_for_status()
    data = resp.json()

    elements = data.get("elements", [])
    print(f"  Received {len(elements)} relations")

    features = []
    for el in elements:
        if el.get("type") != "relation":
            continue

        tags = el.get("tags", {})
        name = tags.get("name", "")

        # Only keep our 11 target wards
        if name not in WARDS:
            continue

        geometry = build_polygon(el.get("members", []))
        if geometry is None:
            print(f"    WARNING: Could not build polygon for {name}")
            continue

        # Enrichment from strategic signals
        ward_signals = signals["wards"].get(name, {})
        composite = ward_signals.get("composite_score", 0)
        alert = ward_signals.get("alert_level", "low")
        saturation_total = ward_signals.get("saturation", {}).get("total", 0)
        friction_pct = ward_signals.get("friction", {}).get("all_pct", 0)

        # Enrichment from risk scores
        ward_risk = risk["by_ward"].get(name, {})
        mean_risk = ward_risk.get("mean_risk", 0)
        high_risk_pct = ward_risk.get("high_pct", 0)

        # Enrichment from spatial interaction
        ward_interaction = interaction["by_ward"].get(name, {})
        mean_pull = ward_interaction.get("mean_pull", 0)
        mean_push = ward_interaction.get("mean_push", 0)
        mean_tension = ward_interaction.get("mean_tension", 0)
        contested = ward_interaction.get("positions", {}).get("contested", 0)
        sweet_spot = ward_interaction.get("positions", {}).get("sweet_spot", 0)

        feature = {
            "type": "Feature",
            "properties": {
                "ward": name,
                "ward_en": WARD_EN[name],
                "composite_score": composite,
                "alert_level": alert,
                "total_facilities": saturation_total,
                "friction_pct": friction_pct,
                "mean_risk": mean_risk,
                "high_risk_pct": high_risk_pct,
                "mean_pull": mean_pull,
                "mean_push": mean_push,
                "mean_tension": mean_tension,
                "contested": contested,
                "sweet_spot": sweet_spot,
            },
            "geometry": geometry,
        }
        features.append(feature)

    print(f"\n  Built {len(features)} ward boundary polygons:")
    for f in sorted(features, key=lambda x: -x["properties"]["composite_score"]):
        p = f["properties"]
        print(f"    {p['ward']} ({p['ward_en']}): "
              f"composite={p['composite_score']:.3f}, "
              f"alert={p['alert_level']}, "
              f"facilities={p['total_facilities']}")

    if len(features) < 11:
        missing = WARDS - {f["properties"]["ward"] for f in features}
        print(f"\n  WARNING: Missing wards: {missing}")

    geojson = {
        "type": "FeatureCollection",
        "features": features,
    }

    with open(OUTPUT_PATH, "w", encoding="utf-8") as f:
        json.dump(geojson, f, ensure_ascii=False, indent=2)

    print(f"\n  Written to {OUTPUT_PATH}")
    print("=" * 70)


if __name__ == "__main__":
    main()
