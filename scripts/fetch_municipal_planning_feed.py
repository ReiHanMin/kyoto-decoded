"""
Build municipal planning intelligence feed for Kyoto City.

This script prioritizes local raw files if present:
  - data/municipal_planning_raw.json
  - data/municipal_planning_raw.txt

If raw feeds are unavailable, it creates a conservative proxy feed from
existing permit/enriched datasets and marks confidence explicitly.

Output:
  data/municipal_planning_feed.json
"""

import json
import os
import re
import sys
from datetime import datetime

sys.stdout.reconfigure(encoding="utf-8", line_buffering=True)

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA_DIR = os.path.join(BASE_DIR, "data")
OUTPUT_PATH = os.path.join(DATA_DIR, "municipal_planning_feed.json")
RAW_JSON = os.path.join(DATA_DIR, "municipal_planning_raw.json")
RAW_TXT = os.path.join(DATA_DIR, "municipal_planning_raw.txt")
PERMITS_ENRICHED = os.path.join(DATA_DIR, "hotel_permits_enriched.geojson")


WARD_MAP_EN_TO_JP = {
    "Kamigyo": "荳贋ｺｬ蛹ｺ",
    "Shimogyo": "荳倶ｺｬ蛹ｺ",
    "Nakagyo": "荳ｭ莠ｬ蛹ｺ",
    "Fushimi": "莨剰ｦ句玄",
    "Kita": "蛹怜玄",
    "Minami": "蜊怜玄",
    "Ukyo": "蜿ｳ莠ｬ蛹ｺ",
    "Yamashina": "螻ｱ遘大玄",
    "Sakyo": "蟾ｦ莠ｬ蛹ｺ",
    "Higashiyama": "譚ｱ螻ｱ蛹ｺ",
    "Nishikyo": "隘ｿ莠ｬ蛹ｺ",
}


def load_json(path):
    if not os.path.isfile(path):
        return None
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except (json.JSONDecodeError, OSError):
        return None


def infer_project_type(text):
    t = (text or "").lower()
    jp = text or ""
    if any(k in t for k in ["hotel", "lodging", "ryokan", "inn"]) or any(
        k in jp for k in ["ホテル", "旅館", "宿泊", "簡易宿所"]
    ):
        return "accommodation"
    if any(k in t for k in ["zoning", "district", "land use"]) or any(
        k in jp for k in ["用途地域", "地区計画", "景観", "高さ制限"]
    ):
        return "zoning_update"
    if any(k in t for k in ["approval", "committee", "permit"]) or any(
        k in jp for k in ["承認", "審議会", "許可", "届出"]
    ):
        return "planning_approval"
    return "other"


def extract_scale(text):
    if not text:
        return None
    m = re.search(r"(\d{2,7})\s*(m2|㎡|平米)", text, re.IGNORECASE)
    if m:
        return {"floor_area_m2": int(m.group(1))}
    n = re.search(r"(\d{1,4})\s*(室|rooms?)", text, re.IGNORECASE)
    if n:
        return {"rooms": int(n.group(1))}
    return None


def extract_timeline(text):
    if not text:
        return None
    m = re.search(r"(20\d{2})[/-年](\d{1,2})", text)
    if not m:
        return None
    year = int(m.group(1))
    month = int(m.group(2))
    if 1 <= month <= 12:
        return f"{year:04d}-{month:02d}"
    return None


def parse_raw_entries():
    if os.path.isfile(RAW_JSON):
        data = load_json(RAW_JSON)
        if isinstance(data, list):
            return data
        if isinstance(data, dict):
            return data.get("entries", []) or []

    if os.path.isfile(RAW_TXT):
        with open(RAW_TXT, "r", encoding="utf-8") as f:
            lines = [x.strip() for x in f if x.strip()]
        return [{"text": ln} for ln in lines]

    return []


def build_from_raw(entries):
    out = []
    for e in entries:
        text = e.get("text") or e.get("title") or e.get("description") or ""
        project_type = infer_project_type(text)
        scale = extract_scale(text)
        timeline = extract_timeline(text)
        ward = e.get("ward")
        if ward in WARD_MAP_EN_TO_JP:
            ward = WARD_MAP_EN_TO_JP[ward]

        confidence = "high" if ward and project_type != "other" else "medium"
        out.append(
            {
                "entry_id": e.get("id") or f"raw-{len(out)+1}",
                "source": "municipal_raw_feed",
                "ingested_at": datetime.now().isoformat(timespec="seconds"),
                "location": ward or e.get("location"),
                "project_type": project_type,
                "scale": scale,
                "timeline_indicator": timeline,
                "confidence": confidence,
                "text_excerpt": text[:280],
            }
        )
    return out


def build_proxy_from_permits():
    gj = load_json(PERMITS_ENRICHED)
    if not gj:
        return []
    feats = gj.get("features", [])
    out = []
    for i, ft in enumerate(feats[-150:], start=1):
        p = ft.get("properties", {})
        permit_year = p.get("permit_year")
        ward = p.get("ward")
        p_type = p.get("type", "") or p.get("type_en", "")
        text = f"{p.get('name', '')} {p_type} {p.get('address', '')}"
        out.append(
            {
                "entry_id": f"proxy-{i}",
                "source": "permit_proxy",
                "ingested_at": datetime.now().isoformat(timespec="seconds"),
                "location": ward,
                "project_type": infer_project_type(text),
                "scale": None,
                "timeline_indicator": f"{permit_year}-01" if permit_year else None,
                "confidence": "low",
                "text_excerpt": text[:280],
            }
        )
    return out


def summarize(entries):
    by_type = {}
    by_ward = {}
    for e in entries:
        t = e.get("project_type", "other")
        w = e.get("location") or "unknown"
        by_type[t] = by_type.get(t, 0) + 1
        by_ward[w] = by_ward.get(w, 0) + 1
    return by_type, by_ward


def main():
    print("=" * 70)
    print("FETCH MUNICIPAL PLANNING FEED (v1.0)")
    print("=" * 70)

    raw_entries = parse_raw_entries()
    if raw_entries:
        entries = build_from_raw(raw_entries)
        mode = "raw_feed"
    else:
        entries = build_proxy_from_permits()
        mode = "proxy_from_permits"

    by_type, by_ward = summarize(entries)

    output = {
        "version": "1.0",
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "mode": mode,
        "methodology": {
            "approach": "rule_based_nlp_extraction",
            "fields": ["location", "project_type", "scale", "timeline_indicator", "confidence"],
            "confidence_policy": {
                "high": "explicit location + clear project type",
                "medium": "partial metadata extraction",
                "low": "proxy inferred from permits",
            },
        },
        "entries": entries,
        "summary": {
            "total_entries": len(entries),
            "by_project_type": by_type,
            "by_location": by_ward,
        },
        "uncertainty_notes": [
            "Municipal announcements are semi-structured and may contain delayed publication.",
            "Proxy mode uses permit-derived records and should not be treated as formal planning approvals.",
        ],
    }

    with open(OUTPUT_PATH, "w", encoding="utf-8") as f:
        json.dump(output, f, ensure_ascii=False, indent=2)

    print(f"  Entries: {len(entries)} ({mode})")
    print(f"  Output:  {OUTPUT_PATH}")
    print("=" * 70)


if __name__ == "__main__":
    main()
