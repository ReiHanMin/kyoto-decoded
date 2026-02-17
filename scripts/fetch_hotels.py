"""
Fetch hotel/ryokan/hostel data from OpenStreetMap via Overpass API.

Queries all accommodation facilities within Kyoto City boundaries
and outputs a GeoJSON file for integration with the Kyoto Decoded map.
"""

import json
import os
import sys
import requests

sys.stdout.reconfigure(line_buffering=True)

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUTPUT_PATH = os.path.join(BASE_DIR, "data", "hotels.geojson")

OVERPASS_URL = "https://overpass-api.de/api/interpreter"

# Query all tourism accommodation in Kyoto City administrative boundary
OVERPASS_QUERY = """
[out:json][timeout:120];
area["name"="京都市"]["admin_level"="7"]->.searchArea;
(
  nwr["tourism"="hotel"](area.searchArea);
  nwr["tourism"="guest_house"](area.searchArea);
  nwr["tourism"="hostel"](area.searchArea);
);
out center body;
"""


def classify_type(tourism_tag, tags):
    """Classify OSM tourism tag into our categories."""
    if tourism_tag == "hotel":
        return "hotel"
    elif tourism_tag == "guest_house":
        # Check if name suggests ryokan
        name = tags.get("name", "") + tags.get("name:en", "")
        if "旅館" in name or "ryokan" in name.lower():
            return "ryokan"
        return "ryokan/guesthouse"
    elif tourism_tag == "hostel":
        return "hostel"
    return "other"


def build_address(tags):
    """Build a readable address from OSM address tags."""
    parts = []
    for key in ["addr:city", "addr:suburb", "addr:quarter", "addr:neighbourhood",
                 "addr:street", "addr:housenumber"]:
        if key in tags:
            parts.append(tags[key])
    if parts:
        return ", ".join(parts)
    return tags.get("addr:full", "")


def extract_feature(element):
    """Convert an Overpass element to a GeoJSON feature."""
    tags = element.get("tags", {})

    # Get coordinates: nodes have lat/lon directly, ways/relations have center
    if element["type"] == "node":
        lon = element["lon"]
        lat = element["lat"]
    elif "center" in element:
        lon = element["center"]["lon"]
        lat = element["center"]["lat"]
    else:
        return None

    tourism_tag = tags.get("tourism", "")
    accom_type = classify_type(tourism_tag, tags)

    # Parse rooms as int if available
    rooms = None
    if "rooms" in tags:
        try:
            rooms = int(tags["rooms"])
        except (ValueError, TypeError):
            rooms = None

    props = {
        "osm_id": element["id"],
        "name": tags.get("name", ""),
        "name_en": tags.get("name:en", ""),
        "type": accom_type,
        "osm_tourism": tourism_tag,
        "rooms": rooms,
        "stars": tags.get("stars", ""),
        "addr": build_address(tags),
        "website": tags.get("website", tags.get("contact:website", "")),
        "phone": tags.get("phone", tags.get("contact:phone", "")),
        "source": "osm",
    }

    return {
        "type": "Feature",
        "properties": props,
        "geometry": {
            "type": "Point",
            "coordinates": [lon, lat],
        },
    }


def main():
    print("Querying Overpass API for Kyoto accommodation facilities...")

    resp = requests.post(OVERPASS_URL, data={"data": OVERPASS_QUERY}, timeout=120)
    resp.raise_for_status()
    data = resp.json()

    elements = data.get("elements", [])
    print(f"Received {len(elements)} elements from Overpass")

    # Convert to GeoJSON features
    features = []
    type_counts = {}
    for el in elements:
        feat = extract_feature(el)
        if feat is None:
            continue
        features.append(feat)
        t = feat["properties"]["type"]
        type_counts[t] = type_counts.get(t, 0) + 1

    print(f"\nConverted to {len(features)} GeoJSON features:")
    for t, c in sorted(type_counts.items()):
        print(f"  {t}: {c}")

    # Count data completeness
    with_name = sum(1 for f in features if f["properties"]["name"])
    with_name_en = sum(1 for f in features if f["properties"]["name_en"])
    with_rooms = sum(1 for f in features if f["properties"]["rooms"] is not None)
    with_stars = sum(1 for f in features if f["properties"]["stars"])
    print(f"\nData completeness:")
    print(f"  Name: {with_name}/{len(features)} ({100*with_name//len(features)}%)")
    print(f"  English name: {with_name_en}/{len(features)} ({100*with_name_en//len(features)}%)")
    print(f"  Rooms: {with_rooms}/{len(features)} ({100*with_rooms//len(features)}%)")
    print(f"  Stars: {with_stars}/{len(features)} ({100*with_stars//len(features)}%)")

    geojson = {
        "type": "FeatureCollection",
        "features": features,
    }

    with open(OUTPUT_PATH, "w", encoding="utf-8") as f:
        json.dump(geojson, f, ensure_ascii=False, indent=2)

    print(f"\nWritten to {OUTPUT_PATH}")


if __name__ == "__main__":
    main()
