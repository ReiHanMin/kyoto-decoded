"""
Fetch Hotel Business Act (旅館業法) permit data from Kyoto City Open Data Portal.

Downloads the latest cumulative permit list (dataset 00039) as an Excel file.
The file contains all currently valid permits with original permit dates,
spanning from the 1950s to the present.

Source: https://data.city.kyoto.lg.jp/dataset/00039/
License: CC-BY 4.0
"""

import os
import sys
import requests
from urllib.parse import quote

sys.stdout.reconfigure(line_buffering=True)

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUTPUT_PATH = os.path.join(BASE_DIR, "data", "hotel_permits_raw.xlsx")

# January 2026 snapshot (latest as of 2026-02-10)
FILENAME = "20260210160013_【HP用】許可施設一覧（2026年01月末）.xlsx"
DOWNLOAD_URL = "https://data.city.kyoto.lg.jp/data/" + quote(FILENAME)

# Fallback: try the resource page to find the download link
RESOURCE_URL = "http://data.city.kyoto.lg.jp/resource/?id=21089"


def main():
    print("=" * 70)
    print("FETCH HOTEL BUSINESS ACT PERMIT DATA")
    print("=" * 70)
    print(f"  Source: Kyoto City Open Data Portal (dataset 00039)")
    print(f"  Snapshot: January 2026")
    print(f"  URL: {DOWNLOAD_URL[:80]}...")

    print("\n  Downloading...")

    headers = {
        "User-Agent": "Mozilla/5.0 (research project; kyoto-decoded)"
    }

    resp = requests.get(DOWNLOAD_URL, headers=headers, timeout=60, stream=True)

    if resp.status_code != 200:
        print(f"  ERROR: HTTP {resp.status_code}")
        print(f"  Trying alternative approach via resource page...")

        # Try fetching the resource page to find download mechanism
        page_resp = requests.get(RESOURCE_URL, headers=headers, timeout=30)
        if page_resp.status_code == 200:
            # Look for upload_file hidden input
            import re
            match = re.search(r'name="upload_file"\s+value="([^"]+)"', page_resp.text)
            if match:
                alt_filename = match.group(1)
                alt_url = "https://data.city.kyoto.lg.jp/data/" + quote(alt_filename)
                print(f"  Found filename: {alt_filename}")
                print(f"  Trying: {alt_url[:80]}...")
                resp = requests.get(alt_url, headers=headers, timeout=60, stream=True)

    if resp.status_code != 200:
        print(f"  FAILED: Could not download file (HTTP {resp.status_code})")
        print(f"  Please download manually from:")
        print(f"    https://data.city.kyoto.lg.jp/dataset/00039/")
        print(f"  Save as: {OUTPUT_PATH}")
        sys.exit(1)

    # Write file
    size = 0
    with open(OUTPUT_PATH, "wb") as f:
        for chunk in resp.iter_content(chunk_size=8192):
            f.write(chunk)
            size += len(chunk)

    size_mb = size / (1024 * 1024)
    print(f"  Downloaded: {size_mb:.2f} MB")

    # Validate
    try:
        import openpyxl
        wb = openpyxl.load_workbook(OUTPUT_PATH, read_only=True)
        sheets = wb.sheetnames
        print(f"  Sheets: {len(sheets)}")

        # Show sheet names and row counts
        print(f"\n  {'Sheet':<20} {'Rows':>6}")
        print(f"  {'-'*20} {'-'*6}")
        for name in sheets:
            ws = wb[name]
            row_count = ws.max_row or 0
            print(f"  {name:<20} {row_count:>6}")

        wb.close()
        print(f"\n  Saved to: {OUTPUT_PATH}")
        print("  OK")

    except Exception as e:
        print(f"  WARNING: Could not validate Excel file: {e}")
        print(f"  File saved but may be corrupted.")

    print("=" * 70)


if __name__ == "__main__":
    main()
