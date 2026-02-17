"""
Geocode minpaku addresses from CSV and output GeoJSON.

Uses Nominatim (OpenStreetMap) API with 1 req/sec rate limiting.
Geocodes at neighborhood (町) level for reliability.
Saves progress to a cache file so it can resume if interrupted.
"""

import csv
import json
import time
import re
import os
import sys
import requests

# Unbuffered output for background execution
sys.stdout.reconfigure(line_buffering=True)

# Paths
BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CSV_PATH = os.path.join(BASE_DIR, "data", "minpaku_50 - Sheet1.csv")
GEOJSON_PATH = os.path.join(BASE_DIR, "data", "minpaku.geojson")
CACHE_PATH = os.path.join(BASE_DIR, "data", "geocode_cache.json")

NOMINATIM_URL = "https://nominatim.openstreetmap.org/search"
HEADERS = {"User-Agent": "KyotoDecodedProject/1.0 (educational research)"}


def strip_to_neighborhood(address):
    """Strip lot numbers and everything after to get neighborhood-level address.
    e.g. '京都府京都市北区小山北上総町３５番地' -> '京都府京都市北区小山北上総町'
    """
    # Strip from the first digit (full-width or half-width) onwards
    return re.sub(r'[０-９0-9].*$', '', address).rstrip('　 ')


def extract_ward(address):
    """Extract just the ward-level address as last resort.
    e.g. '京都府京都市北区...' -> '京都府京都市北区'
    """
    match = re.search(r'(京都府京都市[^区]+区)', address)
    return match.group(1) if match else None


def geocode_address(address, session):
    """Geocode an address with progressive simplification fallbacks."""
    params = {
        "format": "json",
        "limit": 1,
        "countrycodes": "jp",
    }

    # Strategy 1: neighborhood level (most reliable)
    neighborhood = strip_to_neighborhood(address)
    params["q"] = neighborhood
    resp = session.get(NOMINATIM_URL, params=params, headers=HEADERS, timeout=10)
    resp.raise_for_status()
    results = resp.json()
    if results:
        return float(results[0]["lat"]), float(results[0]["lon"]), "neighborhood"

    # Strategy 2: ward level (fallback)
    ward = extract_ward(address)
    if ward:
        time.sleep(1)
        params["q"] = ward
        resp = session.get(NOMINATIM_URL, params=params, headers=HEADERS, timeout=10)
        resp.raise_for_status()
        results = resp.json()
        if results:
            return float(results[0]["lat"]), float(results[0]["lon"]), "ward"

    return None, None, None


def load_cache():
    if os.path.exists(CACHE_PATH):
        with open(CACHE_PATH, "r", encoding="utf-8") as f:
            return json.load(f)
    return {}


def save_cache(cache):
    with open(CACHE_PATH, "w", encoding="utf-8") as f:
        json.dump(cache, f, ensure_ascii=False, indent=2)


def main():
    # Read CSV
    rows = []
    with open(CSV_PATH, "r", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        for row in reader:
            if row["id"].strip():
                rows.append(row)

    total = len(rows)
    print(f"Loaded {total} addresses from CSV")

    # Load cache
    cache = load_cache()
    cached_count = len(cache)
    print(f"Cache has {cached_count} previously geocoded entries")

    # Geocode
    session = requests.Session()
    success = 0
    failed = 0
    skipped = 0

    for i, row in enumerate(rows):
        entry_id = row["id"].strip()
        address = row["address"].strip()

        # Skip if already cached
        if entry_id in cache:
            if cache[entry_id]["lat"] is not None:
                success += 1
            else:
                failed += 1
            skipped += 1
            continue

        # Geocode
        try:
            lat, lon, level = geocode_address(address, session)
        except Exception as e:
            print(f"  [{i+1}/{total}] ERROR {entry_id}: {e}")
            lat, lon, level = None, None, None

        cache[entry_id] = {
            "lat": lat,
            "lon": lon,
            "address": address,
            "date": row["date"].strip(),
        }

        if lat is not None:
            success += 1
            status = f"OK({level})"
        else:
            failed += 1
            status = "FAIL"

        print(f"  [{i+1}/{total}] {status} {entry_id}")

        # Save cache every 25 entries
        if (success + failed) % 25 == 0:
            save_cache(cache)
            print(f"  --- {success} ok / {failed} fail / {skipped} cached ---")

        # Rate limit
        time.sleep(1)

    # Final cache save
    save_cache(cache)

    # Build GeoJSON
    features = []
    for row in rows:
        entry_id = row["id"].strip()
        if entry_id not in cache or cache[entry_id]["lat"] is None:
            continue

        c = cache[entry_id]
        features.append({
            "type": "Feature",
            "properties": {
                "id": entry_id,
                "address": c["address"],
                "date": c["date"],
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

    print(f"\nDone! {len(features)} features written to {GEOJSON_PATH}")
    print(f"Total: {success} geocoded, {failed} failed, {skipped} from cache")


if __name__ == "__main__":
    main()
