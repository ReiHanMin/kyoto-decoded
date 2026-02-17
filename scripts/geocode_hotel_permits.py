"""
Geocode Hotel Business Act permit addresses and output GeoJSON.

Uses jageocoder (offline, Japanese address geocoder) for block-level resolution.
Saves progress to a cache file for resumability.
"""

import csv
import json
import re
import os
import sys

sys.stdout.reconfigure(line_buffering=True)

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CSV_PATH = os.path.join(BASE_DIR, "data", "hotel_permits.csv")
GEOJSON_PATH = os.path.join(BASE_DIR, "data", "hotel_permits.geojson")
CACHE_PATH = os.path.join(BASE_DIR, "data", "hotel_permits_geocode_cache.json")

# Kyoto City bounding box for validation
KYOTO_BOUNDS = {
    "lat_min": 34.85, "lat_max": 35.20,
    "lon_min": 135.60, "lon_max": 135.90,
}

# Level names for reporting
LEVEL_NAMES = {
    1: "prefecture", 2: "county", 3: "city_ward",
    4: "oaza", 5: "aza", 6: "block", 7: "lot",
}


def strip_to_neighborhood(address):
    """Strip lot numbers to get neighborhood-level address."""
    return re.sub(r'[０-９0-9].*$', '', address).rstrip()


def extract_ward(address):
    """Extract ward-level address as last resort."""
    match = re.search(r'(京都市[^区]+区)', address)
    return match.group(1) if match else None


def clean_address(address):
    """Clean address for geocoding."""
    addr = str(address).strip()
    # Remove common noise
    addr = re.sub(r'[　\s]+', '', addr)  # Remove whitespace
    addr = re.sub(r'\(.+?\)', '', addr)  # Remove parenthetical notes
    addr = re.sub(r'（.+?）', '', addr)  # Remove full-width parens
    # Normalize "の" lot separators
    addr = addr.replace('の', '-').replace('ノ', '-')
    return addr


def geocode_address(address, geocoder):
    """Geocode with progressive fallbacks."""
    # Strategy 1: full address (cleaned)
    cleaned = clean_address(address)
    result = geocoder.searchNode(cleaned)
    if result and result[0].node.level >= 4:
        node = result[0].node
        return node.y, node.x, LEVEL_NAMES.get(node.level, str(node.level))

    # Strategy 2: strip lot numbers
    neighborhood = strip_to_neighborhood(cleaned)
    if neighborhood != cleaned:
        result = geocoder.searchNode(neighborhood)
        if result and result[0].node.level >= 4:
            node = result[0].node
            return node.y, node.x, "neighborhood"

    # Strategy 3: ward level
    ward = extract_ward(address)
    if ward:
        result = geocoder.searchNode(ward)
        if result:
            node = result[0].node
            return node.y, node.x, "ward"

    return None, None, None


def in_bounds(lat, lon):
    """Check if coordinates are within Kyoto City."""
    return (KYOTO_BOUNDS["lat_min"] <= lat <= KYOTO_BOUNDS["lat_max"] and
            KYOTO_BOUNDS["lon_min"] <= lon <= KYOTO_BOUNDS["lon_max"])


def load_cache():
    if os.path.exists(CACHE_PATH):
        with open(CACHE_PATH, "r", encoding="utf-8") as f:
            return json.load(f)
    return {}


def save_cache(cache):
    with open(CACHE_PATH, "w", encoding="utf-8") as f:
        json.dump(cache, f, ensure_ascii=False, indent=2)


def main():
    print("=" * 70)
    print("GEOCODE HOTEL BUSINESS ACT PERMITS")
    print("=" * 70)

    # Initialize jageocoder
    print("  Initializing jageocoder...")
    import jageocoder
    jageocoder.init()
    print("  Dictionary loaded.")

    # Read CSV
    rows = []
    with open(CSV_PATH, "r", encoding="utf-8-sig") as f:
        reader = csv.DictReader(f)
        for row in reader:
            if row["name"].strip():
                rows.append(row)

    total = len(rows)
    print(f"  Loaded {total} addresses from CSV")

    # Load cache
    cache = load_cache()
    print(f"  Cache has {len(cache)} previously geocoded entries")

    # Geocode
    success = 0
    failed = 0
    skipped = 0
    out_of_bounds = 0
    level_counts = {}

    for i, row in enumerate(rows):
        name = row["name"].strip()
        address = row["address"].strip()
        cache_key = name + "|" + address

        # Skip if already cached
        if cache_key in cache:
            if cache[cache_key]["lat"] is not None:
                success += 1
                level = cache[cache_key].get("level", "unknown")
                level_counts[level] = level_counts.get(level, 0) + 1
            else:
                failed += 1
            skipped += 1
            continue

        # Geocode
        try:
            lat, lon, level = geocode_address(address, jageocoder)
        except Exception as e:
            lat, lon, level = None, None, None

        # Validate bounds
        if lat is not None and not in_bounds(lat, lon):
            out_of_bounds += 1
            lat, lon, level = None, None, None

        cache[cache_key] = {
            "lat": lat,
            "lon": lon,
            "level": level,
            "name": name,
            "address": address,
        }

        if lat is not None:
            success += 1
            level_counts[level] = level_counts.get(level, 0) + 1
        else:
            failed += 1

        # Progress every 500
        if (i + 1) % 500 == 0:
            pct = 100 * (i + 1) / total
            print(f"  [{i+1}/{total}] ({pct:.0f}%) {success} ok / {failed} fail")

        # Save cache every 500 entries
        if (success + failed - skipped) % 500 == 0 and (success + failed - skipped) > 0:
            save_cache(cache)

    # Final cache save
    save_cache(cache)

    # Build GeoJSON
    features = []
    for row in rows:
        name = row["name"].strip()
        address = row["address"].strip()
        cache_key = name + "|" + address

        if cache_key not in cache or cache[cache_key]["lat"] is None:
            continue

        c = cache[cache_key]
        features.append({
            "type": "Feature",
            "properties": {
                "name": name,
                "ward": row["ward"].strip(),
                "address": address,
                "operator": row["operator"].strip(),
                "type": row["type"].strip(),
                "type_en": row["type_en"].strip(),
                "permit_date": row["permit_date"].strip(),
                "permit_year": int(row["permit_year"]) if row["permit_year"].strip() else None,
                "geocode_level": c["level"],
            },
            "geometry": {
                "type": "Point",
                "coordinates": [c["lon"], c["lat"]],
            },
        })

    geojson = {
        "type": "FeatureCollection",
        "features": features,
    }

    with open(GEOJSON_PATH, "w", encoding="utf-8") as f:
        json.dump(geojson, f, ensure_ascii=False, indent=2)

    # Summary
    print(f"\n{'=' * 70}")
    print(f"GEOCODING RESULTS")
    print(f"{'=' * 70}")
    print(f"  Total addresses: {total}")
    print(f"  Successfully geocoded: {success} ({100*success/total:.1f}%)")
    print(f"  Failed: {failed} ({100*failed/total:.1f}%)")
    if skipped > 0:
        print(f"  From cache: {skipped}")
    if out_of_bounds > 0:
        print(f"  Out of bounds (rejected): {out_of_bounds}")

    print(f"\n  By geocode level:")
    for level, count in sorted(level_counts.items(), key=lambda x: -x[1]):
        print(f"    {level}: {count}")

    print(f"\n  GeoJSON features: {len(features)}")
    print(f"  Saved to: {GEOJSON_PATH}")
    print("=" * 70)


if __name__ == "__main__":
    main()
