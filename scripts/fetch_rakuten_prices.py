"""
Fetch hotel pricing data from Rakuten Travel VacantHotelSearch API.

Queries Kyoto hotels across multiple sample dates, extracts per-night rates,
assigns each hotel to a ward via address regex, and outputs ward-level ADR
distributions.

Requires RAKUTEN_APP_ID environment variable (free registration at
https://webservice.rakuten.co.jp/).

Usage:
    python scripts/fetch_rakuten_prices.py
    python scripts/fetch_rakuten_prices.py --dates 2026-04-01 2026-06-01

Output: data/rakuten_prices.json
"""

import json
import os
import re
import statistics
import sys
import time
from datetime import datetime, timedelta

import requests

sys.stdout.reconfigure(encoding="utf-8", line_buffering=True)

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUTPUT_PATH = os.path.join(BASE_DIR, "data", "rakuten_prices.json")

API_BASE = "https://openapi.rakuten.co.jp/engine/api/Travel/VacantHotelSearch/20170426"

# Kyoto ward search points — (lat, lon) in decimal degrees, with 3km radius
# Each covers a cluster of wards. The Rakuten API uses arc-seconds format
# (decimal_degrees * 3600) and supports max 3km radius per query.
KYOTO_SEARCH_POINTS = [
    # Central/Station — covers 下京区, parts of 南区, 東山区
    (34.9858, 135.7588, "central"),
    # North-central/Imperial Palace — covers 中京区, 上京区
    (35.0233, 135.7620, "north-central"),
    # East — covers 東山区, parts of 左京区
    (35.0086, 135.7850, "east"),
    # North — covers 北区, parts of 左京区
    (35.0500, 135.7600, "north"),
    # West — covers 右京区
    (35.0150, 135.7150, "west"),
    # South/Fushimi — covers 伏見区, parts of 南区
    (34.9370, 135.7600, "south"),
    # Yamashina — covers 山科区
    (34.9850, 135.8200, "yamashina"),
    # Nishikyo — covers 西京区
    (34.9920, 135.6850, "nishikyo"),
]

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


# ---------------------------------------------------------------------------
# Ward extraction (same regex pattern as enrich_hotels.py)
# ---------------------------------------------------------------------------
def extract_ward(address):
    """Extract Kyoto ward from Japanese address string."""
    match = re.search(
        r'(北|上京|左京|中京|東山|山科|下京|南|右京|西京|伏見)区?',
        str(address),
    )
    if match:
        ward = match.group(1)
        return ward if ward.endswith("区") else ward + "区"
    return None


# ---------------------------------------------------------------------------
# Sample date generation
# ---------------------------------------------------------------------------
def generate_sample_dates(custom_dates=None):
    """Generate 4 sample dates covering weekday, weekend, peak, and off-peak.

    Dates are always 2-8 weeks in the future to ensure hotel availability.
    """
    if custom_dates:
        return [(d, "custom") for d in custom_dates]

    today = datetime.now().date()

    # Next Tuesday (weekday baseline) — at least 2 weeks out
    base = today + timedelta(days=14)
    days_until_tue = (1 - base.weekday()) % 7
    if days_until_tue == 0:
        days_until_tue = 7
    weekday_date = base + timedelta(days=days_until_tue)

    # Next Saturday (weekend premium) — at least 2 weeks out
    days_until_sat = (5 - base.weekday()) % 7
    if days_until_sat == 0:
        days_until_sat = 7
    weekend_date = base + timedelta(days=days_until_sat)

    # Peak season (April cherry blossom or November autumn foliage)
    year = today.year
    # Pick whichever peak month is next and at least 2 weeks away
    apr_peak = datetime(year, 4, 15).date()
    if apr_peak <= today + timedelta(days=14):
        apr_peak = datetime(year + 1, 4, 15).date()
    nov_peak = datetime(year, 11, 15).date()
    if nov_peak <= today + timedelta(days=14):
        nov_peak = datetime(year + 1, 11, 15).date()
    peak_date = min(apr_peak, nov_peak)

    # Off-peak (January or June, whichever is next)
    jan_off = datetime(year, 1, 20).date()
    if jan_off <= today + timedelta(days=14):
        jan_off = datetime(year + 1, 1, 20).date()
    jun_off = datetime(year, 6, 10).date()
    if jun_off <= today + timedelta(days=14):
        jun_off = datetime(year + 1, 6, 10).date()
    offpeak_date = min(jan_off, jun_off)

    dates = [
        (weekday_date, "weekday"),
        (weekend_date, "weekend"),
        (peak_date, "peak"),
        (offpeak_date, "off-peak"),
    ]

    # Sort chronologically and deduplicate
    seen = set()
    unique = []
    for d, label in sorted(dates, key=lambda x: x[0]):
        if d not in seen:
            seen.add(d)
            unique.append((d, label))

    return unique


# ---------------------------------------------------------------------------
# API query
# ---------------------------------------------------------------------------
def query_vacant_hotels(app_id, access_key, checkin_date, lat, lon,
                        radius=3, page=1):
    """Query Rakuten VacantHotelSearch for a single page using lat/lng."""
    checkout = checkin_date + timedelta(days=1)

    # Rakuten uses arc-seconds: decimal_degrees * 3600
    lat_arcsec = round(lat * 3600, 2)
    lon_arcsec = round(lon * 3600, 2)

    params = {
        "applicationId": app_id,
        "accessKey": access_key,
        "format": "json",
        "latitude": lat_arcsec,
        "longitude": lon_arcsec,
        "searchRadius": radius,
        "checkinDate": checkin_date.strftime("%Y-%m-%d"),
        "checkoutDate": checkout.strftime("%Y-%m-%d"),
        "adultNum": 2,
        "hits": 30,
        "page": page,
    }

    headers = {
        "Referer": "https://www.rakuten.co.jp/",
        "Origin": "https://www.rakuten.co.jp/",
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/120.0.0.0",
    }
    resp = requests.get(API_BASE, params=params, headers=headers, timeout=30)
    resp.raise_for_status()
    return resp.json()


def extract_hotel_data(hotel_group, sample_date):
    """Extract structured data from a single Rakuten hotel result."""
    # Rakuten wraps hotel data in a list of info blocks
    basic_info = {}
    room_info = {}

    for block in hotel_group.get("hotel", []):
        if "hotelBasicInfo" in block:
            basic_info = block["hotelBasicInfo"]
        if "roomInfo" in block:
            # roomInfo is a list of room blocks
            for room_block in block["roomInfo"]:
                if "dailyCharge" in room_block:
                    room_info = room_block["dailyCharge"]
                elif "roomBasicInfo" in room_block:
                    room_info.update(room_block.get("roomBasicInfo", {}))

    if not basic_info:
        return None

    # Build full address from address fields
    addr1 = basic_info.get("address1", "")
    addr2 = basic_info.get("address2", "")
    full_address = addr1 + addr2

    ward = extract_ward(full_address)

    # Extract rate — try rakutenCharge first, fall back to hotelMinCharge
    rate = room_info.get("rakutenCharge") or basic_info.get("hotelMinCharge")
    if rate is None:
        return None

    try:
        rate = int(rate)
    except (ValueError, TypeError):
        return None

    if rate <= 0:
        return None

    return {
        "hotel_no": basic_info.get("hotelNo"),
        "hotel_name": basic_info.get("hotelName", ""),
        "ward": ward,
        "address": full_address,
        "latitude": basic_info.get("latitude"),
        "longitude": basic_info.get("longitude"),
        "rate_per_night": rate,
        "review_score": basic_info.get("reviewAverage"),
        "review_count": basic_info.get("reviewCount"),
        "sample_date": sample_date.strftime("%Y-%m-%d"),
    }


# ---------------------------------------------------------------------------
# Aggregation
# ---------------------------------------------------------------------------
def compute_ward_stats(hotels):
    """Compute per-ward ADR statistics from collected hotel data."""
    ward_data = {}
    all_rates = []

    for ward in WARDS:
        ward_hotels = [h for h in hotels if h["ward"] == ward]
        rates = [h["rate_per_night"] for h in ward_hotels]

        if not rates:
            ward_data[ward] = {
                "name_en": WARD_EN.get(ward, ward),
                "hotel_count": 0,
                "adr_median": None,
                "adr_mean": None,
                "adr_p25": None,
                "adr_p75": None,
                "adr_min": None,
                "adr_max": None,
                "by_date": {},
            }
            continue

        all_rates.extend(rates)
        sorted_rates = sorted(rates)
        p25_idx = len(sorted_rates) // 4
        p75_idx = 3 * len(sorted_rates) // 4

        # Per-date breakdown
        by_date = {}
        date_groups = {}
        for h in ward_hotels:
            d = h["sample_date"]
            date_groups.setdefault(d, []).append(h["rate_per_night"])

        for d, d_rates in sorted(date_groups.items()):
            by_date[d] = {
                "count": len(d_rates),
                "median": round(statistics.median(d_rates)),
                "mean": round(statistics.mean(d_rates)),
            }

        ward_data[ward] = {
            "name_en": WARD_EN.get(ward, ward),
            "hotel_count": len(set(h["hotel_no"] for h in ward_hotels)),
            "adr_median": round(statistics.median(rates)),
            "adr_mean": round(statistics.mean(rates)),
            "adr_p25": sorted_rates[p25_idx] if len(sorted_rates) > 3 else None,
            "adr_p75": sorted_rates[p75_idx] if len(sorted_rates) > 3 else None,
            "adr_min": min(rates),
            "adr_max": max(rates),
            "by_date": by_date,
        }

    # City summary
    city_summary = {}
    if all_rates:
        unique_hotels = len(set(h["hotel_no"] for h in hotels if h["hotel_no"]))
        city_summary = {
            "total_hotels": unique_hotels,
            "total_observations": len(all_rates),
            "adr_median": round(statistics.median(all_rates)),
            "adr_mean": round(statistics.mean(all_rates)),
            "adr_min": min(all_rates),
            "adr_max": max(all_rates),
        }

    return ward_data, city_summary


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------
def main():
    import argparse

    parser = argparse.ArgumentParser(
        description="Fetch hotel prices from Rakuten Travel API"
    )
    parser.add_argument(
        "--dates", nargs="+",
        help="Custom sample dates (YYYY-MM-DD format)",
    )
    args = parser.parse_args()

    print("=" * 70)
    print("FETCH RAKUTEN PRICES (v1.0)")
    print("=" * 70)

    # Check API keys
    app_id = os.environ.get("RAKUTEN_APP_ID")
    access_key = os.environ.get("RAKUTEN_ACCESS_KEY")
    if not app_id or not access_key:
        missing = []
        if not app_id:
            missing.append("RAKUTEN_APP_ID")
        if not access_key:
            missing.append("RAKUTEN_ACCESS_KEY")
        print(f"\n  Missing environment variable(s): {', '.join(missing)}")
        print("  To enable Rakuten price fetching:")
        print("    1. Register at https://webservice.rakuten.co.jp/")
        print("    2. Create an application to get Application ID + Access Key")
        print("    3. Set the environment variables:")
        print('       set RAKUTEN_APP_ID=your_application_id  (Windows)')
        print('       set RAKUTEN_ACCESS_KEY=your_access_key  (Windows)')
        print("\n  Skipping Rakuten fetch (pipeline will use proxy-based ADR).")
        print("=" * 70)
        sys.exit(0)

    print(f"  API keys: set (RAKUTEN_APP_ID + RAKUTEN_ACCESS_KEY)")

    # Generate sample dates
    custom_dates = None
    if args.dates:
        custom_dates = []
        for d in args.dates:
            try:
                custom_dates.append(datetime.strptime(d, "%Y-%m-%d").date())
            except ValueError:
                print(f"  WARNING: Invalid date format '{d}', skipping")

    sample_dates = generate_sample_dates(custom_dates)

    print(f"  Sample dates:")
    for d, label in sample_dates:
        print(f"    {d.strftime('%Y-%m-%d')} ({d.strftime('%a')}) — {label}")
    print(f"  Search points: {len(KYOTO_SEARCH_POINTS)} (lat/lng with 3km radius each)")

    # Collect hotel data across all dates × search points
    all_hotels = []
    seen_keys = set()  # (hotel_no, sample_date) to deduplicate across overlapping points
    total_requests = 0

    for checkin_date, label in sample_dates:
        print(f"\n  Querying {checkin_date.strftime('%Y-%m-%d')} ({label})...")

        date_count = 0

        for lat, lon, point_name in KYOTO_SEARCH_POINTS:
            print(f"    Search point: {point_name} ({lat:.4f}, {lon:.4f})")
            page = 1

            consecutive_empty = 0
            point_new_total = 0

            while True:
                try:
                    data = query_vacant_hotels(
                        app_id, access_key, checkin_date, lat, lon, page=page,
                    )
                except requests.exceptions.HTTPError as e:
                    if e.response is not None and e.response.status_code == 404:
                        body_snip = ""
                        try:
                            body_snip = e.response.text[:300]
                        except Exception:
                            pass
                        if page == 1:
                            print(f"      No results (404)")
                            if body_snip:
                                print(f"      Detail: {body_snip}")
                        break
                    # Other HTTP errors — log response body for debugging
                    body = ""
                    if e.response is not None:
                        try:
                            body = e.response.text[:500]
                        except Exception:
                            pass
                    print(f"      WARNING: HTTP {e.response.status_code} on page {page}: {e}")
                    if body:
                        print(f"      Response body: {body}")
                    break
                except requests.exceptions.RequestException as e:
                    print(f"      WARNING: Request failed on page {page}: {e}")
                    break

                total_requests += 1

                # Check for error response in JSON body
                if "error" in data:
                    error_msg = data["error"]
                    if isinstance(error_msg, list):
                        error_msg = error_msg[0] if error_msg else "Unknown error"
                    if isinstance(error_msg, dict):
                        error_msg = error_msg.get("message", str(error_msg))
                    print(f"      API error: {error_msg}")
                    break

                # Extract hotels from response
                hotel_list = data.get("hotels", [])
                if not hotel_list:
                    break

                page_new = 0
                for hotel_group in hotel_list:
                    hotel = extract_hotel_data(hotel_group, checkin_date)
                    if hotel:
                        # Deduplicate: same hotel on same date from overlapping points
                        key = (hotel["hotel_no"], hotel["sample_date"])
                        if key not in seen_keys:
                            seen_keys.add(key)
                            all_hotels.append(hotel)
                            page_new += 1
                            date_count += 1

                point_new_total += page_new

                # Skip logging pages with 0 new (reduces noise)
                if page_new > 0:
                    print(f"      Page {page}: {page_new} new hotels")
                    consecutive_empty = 0
                else:
                    consecutive_empty += 1

                # Stop paginating if 3+ consecutive pages have 0 new hotels
                # (remaining pages are all duplicates from overlapping search points)
                if consecutive_empty >= 3:
                    print(f"      Skipping remaining pages (all duplicates)")
                    break

                # Check pagination
                paging = data.get("pagingInfo", {})
                page_count_total = paging.get("pageCount", 1)
                if page >= page_count_total:
                    break

                page += 1
                time.sleep(1)  # Rate limit: 1 req/sec

            if point_new_total > 0:
                print(f"      → {point_new_total} new from {point_name}")

            # Delay between search points
            time.sleep(1)

        if date_count > 0:
            print(f"    Subtotal: {date_count} hotels for this date")

        # Delay between dates
        time.sleep(1)

    print(f"\n  Hotels collected: {len(all_hotels)} (across {len(sample_dates)} dates)")

    if not all_hotels:
        print("  WARNING: No hotel data collected.")
        print("  This may indicate an API issue or incorrect area codes.")
        # Write empty output so pipeline doesn't fail on missing file
        output = {
            "version": "1.0",
            "fetched_at": datetime.now().isoformat(timespec="seconds"),
            "status": "no_data",
            "api_requests": total_requests,
            "sample_dates": [d.strftime("%Y-%m-%d") for d, _ in sample_dates],
            "by_ward": {},
            "city_summary": {},
        }
        with open(OUTPUT_PATH, "w", encoding="utf-8") as f:
            json.dump(output, f, ensure_ascii=False, indent=2)
        print(f"  Saved empty result to {OUTPUT_PATH}")
        print("=" * 70)
        return

    # Count unique hotels and ward coverage
    unique_ids = set(h["hotel_no"] for h in all_hotels if h["hotel_no"])
    assigned = [h for h in all_hotels if h["ward"]]
    unassigned = [h for h in all_hotels if not h["ward"]]
    wards_covered = set(h["ward"] for h in assigned)

    print(f"  Unique hotels: {len(unique_ids)}")
    print(f"  Ward assignment: {len(assigned)}/{len(all_hotels)} "
          f"({len(wards_covered)}/{len(WARDS)} wards)")

    if unassigned:
        print(f"  Unassigned addresses (sample):")
        for h in unassigned[:5]:
            print(f"    {h['hotel_name']}: {h['address']}")

    # Compute statistics (only from ward-assigned hotels)
    ward_data, city_summary = compute_ward_stats(assigned)

    # Print summary
    print(f"\n  Ward ADR summary (median yen/night):")
    for ward in sorted(WARDS, key=lambda w: -(ward_data[w]["adr_median"] or 0)):
        stats = ward_data[ward]
        if stats["adr_median"]:
            print(f"    {ward} ({WARD_EN[ward]}): "
                  f"¥{stats['adr_median']:,} "
                  f"({stats['hotel_count']} hotels)")
        else:
            print(f"    {ward} ({WARD_EN[ward]}): no data")

    if city_summary:
        print(f"\n  City-wide: ¥{city_summary['adr_median']:,} median "
              f"({city_summary['total_hotels']} unique hotels)")

    # Build output
    output = {
        "version": "1.0",
        "source": "Rakuten Travel VacantHotelSearch API",
        "fetched_at": datetime.now().isoformat(timespec="seconds"),
        "status": "complete",
        "api_requests": total_requests,
        "sample_dates": [d.strftime("%Y-%m-%d") for d, _ in sample_dates],
        "date_labels": {
            d.strftime("%Y-%m-%d"): label for d, label in sample_dates
        },
        "by_ward": ward_data,
        "city_summary": city_summary,
        "hotels": [
            {
                "hotel_no": h["hotel_no"],
                "hotel_name": h["hotel_name"],
                "ward": h["ward"],
                "latitude": h["latitude"],
                "longitude": h["longitude"],
                "rate_per_night": h["rate_per_night"],
                "review_score": h["review_score"],
                "sample_date": h["sample_date"],
            }
            for h in all_hotels
            if h["ward"]  # Only include ward-assigned hotels
        ],
    }

    with open(OUTPUT_PATH, "w", encoding="utf-8") as f:
        json.dump(output, f, ensure_ascii=False, indent=2)

    print(f"\n  Saved to {OUTPUT_PATH}")
    print("=" * 70)


if __name__ == "__main__":
    main()
