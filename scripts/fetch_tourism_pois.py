"""
Fetch tourism POIs (temples, shrines, stations, attractions) from OpenStreetMap
via Overpass API for spatial interaction modeling.

These POIs represent "tourism pull" factors — the demand-side forces that
attract accommodation facilities to specific locations.
"""

import json
import os
import sys
import requests

sys.stdout.reconfigure(encoding="utf-8", line_buffering=True)

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUTPUT_PATH = os.path.join(BASE_DIR, "data", "tourism_pois.geojson")

OVERPASS_URL = "https://overpass-api.de/api/interpreter"

OVERPASS_QUERY = """
[out:json][timeout:120];
area["name"="京都市"]["admin_level"="7"]->.searchArea;
(
  nwr["amenity"="place_of_worship"]["religion"="buddhist"](area.searchArea);
  nwr["amenity"="place_of_worship"]["religion"="shinto"](area.searchArea);
  nwr["tourism"="attraction"](area.searchArea);
  nwr["tourism"="museum"](area.searchArea);
  nwr["historic"](area.searchArea);
  nwr["railway"="station"](area.searchArea);
  nwr["railway"="halt"](area.searchArea);
);
out center body;
"""

# POI type classification and weighting
def classify_poi(tags):
    """Classify an OSM element into a POI type with importance weight."""
    amenity = tags.get("amenity", "")
    religion = tags.get("religion", "")
    tourism = tags.get("tourism", "")
    historic = tags.get("historic", "")
    railway = tags.get("railway", "")

    if amenity == "place_of_worship" and religion == "buddhist":
        return "temple", 3
    if amenity == "place_of_worship" and religion == "shinto":
        return "shrine", 3
    if tourism == "attraction":
        return "attraction", 2
    if tourism == "museum":
        return "museum", 2
    if railway in ("station", "halt"):
        return "station", 2
    if historic:
        return "historic", 1

    return "other", 1


def extract_feature(element):
    """Convert an Overpass element to a GeoJSON feature."""
    tags = element.get("tags", {})

    # Get coordinates
    if element["type"] == "node":
        lon, lat = element["lon"], element["lat"]
    elif "center" in element:
        lon, lat = element["center"]["lon"], element["center"]["lat"]
    else:
        return None

    poi_type, poi_weight = classify_poi(tags)

    return {
        "type": "Feature",
        "properties": {
            "osm_id": element["id"],
            "name": tags.get("name", ""),
            "name_en": tags.get("name:en", ""),
            "poi_type": poi_type,
            "poi_weight": poi_weight,
        },
        "geometry": {
            "type": "Point",
            "coordinates": [lon, lat],
        },
    }


def main():
    print("=" * 70)
    print("FETCH TOURISM POIs FROM OVERPASS API")
    print("=" * 70)

    print("  Querying Overpass API...")
    resp = requests.post(OVERPASS_URL, data={"data": OVERPASS_QUERY}, timeout=120)
    resp.raise_for_status()
    data = resp.json()

    elements = data.get("elements", [])
    print(f"  Received {len(elements)} elements")

    # Convert to GeoJSON, deduplicating by osm_id
    seen = set()
    features = []
    type_counts = {}

    for el in elements:
        if el["id"] in seen:
            continue
        seen.add(el["id"])

        feat = extract_feature(el)
        if feat is None:
            continue

        features.append(feat)
        t = feat["properties"]["poi_type"]
        type_counts[t] = type_counts.get(t, 0) + 1

    print(f"\n  {len(features)} unique POI features:")
    for t, c in sorted(type_counts.items(), key=lambda x: -x[1]):
        print(f"    {t}: {c}")

    # Spot-check key landmarks
    names = [f["properties"]["name"] for f in features]
    landmarks = ["金閣寺", "清水寺", "伏見稲荷大社", "京都駅"]
    print(f"\n  Landmark spot-check:")
    for lm in landmarks:
        found = any(lm in n for n in names)
        print(f"    {lm}: {'FOUND' if found else 'MISSING'}")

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
