"""
Parse Hotel Business Act (旅館業法) permit data from Excel.

Reads English-language ward sheets from the raw Excel file.
Extracts name, ward, address, operator, type, and permit date.
Excludes off-site front desk entries.
Outputs a clean CSV for geocoding.
"""

import os
import sys
import pandas as pd

sys.stdout.reconfigure(line_buffering=True, encoding="utf-8")

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
INPUT_PATH = os.path.join(BASE_DIR, "data", "hotel_permits_raw.xlsx")
OUTPUT_PATH = os.path.join(BASE_DIR, "data", "hotel_permits.csv")

# English sheet names (one per ward)
WARD_SHEETS = [
    "Kita-ku", "Kamigyo-ku", "Sakyo-ku", "Nakagyo-ku",
    "Higashiyama-ku", "Yamashina-ku", "Shimogyo-ku",
    "Minami-ku", "Ukyo-ku", "Nisikyo-ku", "Fushimi-ku"
]

# Column mapping (English sheet layout)
COL_MAP = {
    0: "name",
    1: "ward",
    2: "address",
    3: "operator",
    4: "type",
    5: "permit_date"
}

# Type classification
TYPE_MAP = {
    "hotel_ryokan": "hotel_ryokan",
    "simple_lodging": "simple_lodging",
}

# Type strings to exclude (off-site front desks)
EXCLUDE_TYPES = ["front_desk"]


def classify_type(type_str):
    """Classify Japanese accommodation type string."""
    s = str(type_str).strip()
    if s in ("", "nan", "None"):
        return None
    if "玄関帳場" in s or "玄関" in s:
        return "front_desk"
    if "旅館" in s or "ホテル" in s:
        return "hotel_ryokan"
    if "簡易" in s:
        return "simple_lodging"
    return "other"


def normalize_address(address, ward):
    """Ensure address has 京都市 prefix for geocoding."""
    addr = str(address).strip()
    if addr in ("", "nan", "None"):
        return ""
    # Already has 京都市 prefix
    if addr.startswith("京都市") or addr.startswith("京都府京都市"):
        return addr
    # Has ward but no city
    if any(w in addr for w in ["区", "ku"]):
        return "京都市" + addr
    # Add city + ward
    ward_jp = ward_en_to_jp(ward)
    if ward_jp:
        return "京都市" + ward_jp + addr
    return "京都市" + addr


def ward_en_to_jp(ward_en):
    """Convert English ward name to Japanese."""
    mapping = {
        "Kita-ku": "北区",
        "Kamigyo-ku": "上京区",
        "Sakyo-ku": "左京区",
        "Nakagyo-ku": "中京区",
        "Higashiyama-ku": "東山区",
        "Yamashina-ku": "山科区",
        "Shimogyo-ku": "下京区",
        "Minami-ku": "南区",
        "Ukyo-ku": "右京区",
        "Nisikyo-ku": "西京区",
        "Nishikyo-ku": "西京区",
        "Fushimi-ku": "伏見区",
    }
    return mapping.get(str(ward_en).strip(), "")


def main():
    print("=" * 70)
    print("PARSE HOTEL BUSINESS ACT PERMIT DATA")
    print("=" * 70)

    if not os.path.exists(INPUT_PATH):
        print(f"  ERROR: {INPUT_PATH} not found")
        print("  Run fetch_hotel_permits.py first.")
        sys.exit(1)

    all_rows = []

    for sheet_name in WARD_SHEETS:
        print(f"  Reading {sheet_name}...", end="")

        try:
            df = pd.read_excel(
                INPUT_PATH,
                sheet_name=sheet_name,
                header=0,
                usecols=range(6),
                engine="openpyxl"
            )
        except Exception as e:
            print(f" ERROR: {e}")
            continue

        # Rename columns by position
        df.columns = ["name", "ward", "address", "operator", "type", "permit_date"]

        # Drop fully empty rows
        df = df.dropna(how="all")

        # Drop rows where name is empty (formatting rows)
        df = df[df["name"].notna() & (df["name"].astype(str).str.strip() != "")]

        # Classify types
        df["type_en"] = df["type"].apply(classify_type)

        # Exclude front desks
        before = len(df)
        df = df[~df["type_en"].isin(EXCLUDE_TYPES)]
        excluded = before - len(df)

        # Parse dates
        df["permit_date"] = pd.to_datetime(df["permit_date"], errors="coerce")
        df["permit_year"] = df["permit_date"].dt.year.astype("Int64")

        # Format permit_date as string
        df["permit_date"] = df["permit_date"].dt.strftime("%Y-%m-%d")

        # Normalize addresses
        df["address"] = df.apply(
            lambda r: normalize_address(r["address"], r["ward"]), axis=1
        )

        # Convert ward to Japanese
        df["ward_jp"] = df["ward"].apply(ward_en_to_jp)

        # Clean operator (remove newlines)
        df["operator"] = df["operator"].astype(str).str.replace(r"\n", " ", regex=True).str.strip()

        # Clean name
        df["name"] = df["name"].astype(str).str.strip()

        count = len(df)
        print(f" {count} facilities ({excluded} front desks excluded)")

        all_rows.append(df)

    # Combine all wards
    combined = pd.concat(all_rows, ignore_index=True)

    # Drop rows with null types or unclassified
    combined = combined[combined["type_en"].isin(["hotel_ryokan", "simple_lodging"])]

    # Drop duplicates (same name + same address + same date)
    before = len(combined)
    combined = combined.drop_duplicates(subset=["name", "address", "permit_date"], keep="first")
    dupes = before - len(combined)
    if dupes > 0:
        print(f"\n  Dropped {dupes} duplicate rows")

    # Select output columns
    output = combined[["name", "ward_jp", "address", "operator", "type", "type_en",
                        "permit_date", "permit_year"]].copy()
    output = output.rename(columns={"ward_jp": "ward"})

    # Save
    output.to_csv(OUTPUT_PATH, index=False, encoding="utf-8-sig")

    # Summary
    print(f"\n{'=' * 70}")
    print(f"SUMMARY")
    print(f"{'=' * 70}")
    print(f"  Total facilities: {len(output)}")
    print(f"\n  By type:")
    for t, count in output["type_en"].value_counts().items():
        pct = 100 * count / len(output)
        print(f"    {t}: {count} ({pct:.1f}%)")

    print(f"\n  By ward:")
    for w, count in output["ward"].value_counts().items():
        print(f"    {w}: {count}")

    print(f"\n  Date range: {output['permit_year'].min()} - {output['permit_year'].max()}")

    # Year distribution (decade bins)
    print(f"\n  By decade:")
    decades = output["permit_year"].dropna().astype(int) // 10 * 10
    for decade, count in sorted(decades.value_counts().items()):
        print(f"    {int(decade)}s: {count}")

    null_dates = output["permit_date"].isna().sum()
    if null_dates > 0:
        print(f"\n  WARNING: {null_dates} rows with null dates")

    null_addr = (output["address"] == "").sum()
    if null_addr > 0:
        print(f"  WARNING: {null_addr} rows with empty addresses")

    print(f"\n  Saved to: {OUTPUT_PATH}")
    print("=" * 70)


if __name__ == "__main__":
    main()
