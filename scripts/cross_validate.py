"""
Cross-source validation: compare permits, OSM hotels, and minpaku
registrations to detect discrepancies between regulatory record
and operational reality.

Three pairwise matching passes:
1. Permit <-> OSM (spatial + name similarity)
2. Permit <-> Minpaku (spatial + address components)
3. OSM <-> Minpaku (spatial only)

Six discrepancy categories:
- unmatched_osm: OSM hotel with no matching permit
- unmatched_permit: permit with no operational presence
- type_mismatch: OSM type disagrees with permit type
- regulatory_lag: >5 year gap between permit and minpaku registration
- minpaku_cluster: 3+ minpaku registrations near a single permit
- none: confirmed or tentative match
"""

import json
import os
import re
import sys
from collections import Counter
from difflib import SequenceMatcher

import geopandas as gpd
import numpy as np
import pandas as pd

sys.stdout.reconfigure(encoding="utf-8", line_buffering=True)

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PERMITS_PATH = os.path.join(BASE_DIR, "data", "hotel_permits_enriched.geojson")
MINPAKU_PATH = os.path.join(BASE_DIR, "data", "minpaku_enriched.geojson")
HOTELS_PATH = os.path.join(BASE_DIR, "data", "hotels_enriched.geojson")
WARDS_PATH = os.path.join(BASE_DIR, "data", "ward_boundaries.geojson")
OUTPUT_GEOJSON = os.path.join(BASE_DIR, "data", "cross_validation.geojson")
OUTPUT_JSON = os.path.join(BASE_DIR, "data", "cross_validation.json")

METRIC_CRS = "EPSG:6674"
CANDIDATE_RADIUS = 100  # meters
MATCH_THRESHOLD = 0.5
TENTATIVE_THRESHOLD = 0.3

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

# Type compatibility: (osm_type, permit_type) -> compatible?
TYPE_COMPAT = {
    ("hotel", "hotel_ryokan"): True,
    ("ryokan", "hotel_ryokan"): True,
    ("ryokan/guesthouse", "hotel_ryokan"): True,
    ("hostel", "simple_lodging"): True,
    ("hotel", "simple_lodging"): False,
    ("hostel", "hotel_ryokan"): False,
    ("ryokan", "simple_lodging"): False,
    ("ryokan/guesthouse", "simple_lodging"): False,
}


def extract_ward(addr):
    match = re.search(r"(北|上京|左京|中京|東山|山科|下京|南|右京|西京|伏見)区", str(addr))
    return match.group(0) if match else ""


def extract_address_parts(addr):
    """Extract ward + neighborhood from a Japanese address for comparison."""
    addr = str(addr).strip()
    addr = re.sub(r"^京都府", "", addr)
    addr = re.sub(r"^京都市", "", addr)

    ward = extract_ward(addr)
    neighborhood = ""
    if ward and ward in addr:
        after_ward = addr.split(ward, 1)[-1]
        neigh_match = re.match(r"([^\d０-９0-9]+)", after_ward)
        if neigh_match:
            neighborhood = neigh_match.group(1).strip()

    return ward, neighborhood


# --- Confidence scoring functions ---

def permit_osm_confidence(permit_row, osm_row, distance_m):
    """Confidence for permit <-> OSM match (spatial + name)."""
    dist_score = max(0, 1.0 - (distance_m / 120.0))

    permit_name = str(permit_row.get("name", "") or "").strip()
    osm_name = str(osm_row.get("name", "") or "").strip()
    osm_name_en = str(osm_row.get("name_en", "") or "").strip()

    name_score = 0.0
    if permit_name and osm_name:
        name_score = SequenceMatcher(None, permit_name, osm_name).ratio()
    if permit_name and osm_name_en:
        name_score = max(name_score,
                         SequenceMatcher(None, permit_name, osm_name_en).ratio())

    zone_agree = 1.0 if permit_row.get("zone_class") == osm_row.get("zone_class") else 0.0
    scenic_agree = 1.0 if bool(permit_row.get("in_scenic")) == bool(osm_row.get("in_scenic")) else 0.0

    return round(0.35 * dist_score + 0.40 * name_score +
                 0.15 * zone_agree + 0.10 * scenic_agree, 3)


def permit_minpaku_confidence(permit_row, minpaku_row, distance_m):
    """Confidence for permit <-> minpaku match (spatial + address)."""
    dist_score = max(0, 1.0 - (distance_m / 120.0))

    p_ward, p_neigh = extract_address_parts(permit_row.get("address", ""))
    m_ward, m_neigh = extract_address_parts(minpaku_row.get("address", ""))

    ward_score = 1.0 if (p_ward and p_ward == m_ward) else 0.0

    neigh_score = 0.0
    if p_neigh and m_neigh:
        neigh_score = SequenceMatcher(None, p_neigh, m_neigh).ratio()

    zone_agree = 1.0 if permit_row.get("zone_class") == minpaku_row.get("zone_class") else 0.0
    scenic_agree = 1.0 if bool(permit_row.get("in_scenic")) == bool(minpaku_row.get("in_scenic")) else 0.0

    return round(0.30 * dist_score + 0.15 * ward_score +
                 0.25 * neigh_score + 0.15 * zone_agree +
                 0.15 * scenic_agree, 3)


def osm_minpaku_confidence(osm_row, minpaku_row, distance_m):
    """Confidence for OSM <-> minpaku match (spatial only)."""
    dist_score = max(0, 1.0 - (distance_m / 120.0))
    zone_agree = 1.0 if osm_row.get("zone_class") == minpaku_row.get("zone_class") else 0.0
    scenic_agree = 1.0 if bool(osm_row.get("in_scenic")) == bool(minpaku_row.get("in_scenic")) else 0.0

    return round(0.60 * dist_score + 0.25 * zone_agree + 0.15 * scenic_agree, 3)


def spatial_candidates(source_gdf, target_gdf, radius_m):
    """Find candidate pairs within radius using spatial join, with distances."""
    src_m = source_gdf.to_crs(METRIC_CRS)
    tgt_m = target_gdf.to_crs(METRIC_CRS)

    src_buffered = src_m.copy()
    src_buffered["geometry"] = src_m.geometry.buffer(radius_m)

    tgt_points = tgt_m[["geometry"]].copy()
    tgt_points["_tgt_idx"] = range(len(tgt_points))

    joined = gpd.sjoin(src_buffered, tgt_points, how="inner", predicate="intersects")

    candidates = []
    for src_idx, row in joined.iterrows():
        tgt_idx = int(row["_tgt_idx"])
        dist = src_m.geometry.iloc[src_idx].distance(tgt_m.geometry.iloc[tgt_idx])
        candidates.append((src_idx, tgt_idx, round(float(dist), 1)))

    return candidates


def greedy_match(pairs):
    """Greedy best-match: claim highest confidence first, no double-claiming."""
    sorted_pairs = sorted(pairs, key=lambda x: -x["confidence"])
    claimed_src = set()
    claimed_tgt = set()
    matches = []

    for p in sorted_pairs:
        if p["src_idx"] in claimed_src or p["tgt_idx"] in claimed_tgt:
            continue
        claimed_src.add(p["src_idx"])
        claimed_tgt.add(p["tgt_idx"])
        matches.append(p)

    return matches


def assign_osm_wards(hotels, wards_path):
    """Fill missing ward fields for OSM hotels via point-in-polygon join."""
    wards = gpd.read_file(wards_path)
    wards = wards.to_crs("EPSG:4326")

    needs_ward = hotels["ward"].isna() | (hotels["ward"] == "")
    if needs_ward.sum() == 0:
        return hotels

    ward_join = gpd.sjoin(
        hotels[needs_ward], wards[["ward", "geometry"]],
        how="left", predicate="within"
    )
    ward_join = ward_join[~ward_join.index.duplicated(keep="first")]

    hotels.loc[needs_ward, "ward"] = ward_join["ward_right"].values
    return hotels


def main():
    print("=" * 70)
    print("CROSS-SOURCE VALIDATION")
    print("=" * 70)

    # Load datasets
    permits = gpd.read_file(PERMITS_PATH)
    hotels = gpd.read_file(HOTELS_PATH)
    minpaku = gpd.read_file(MINPAKU_PATH)

    print(f"  Permits: {len(permits)}, OSM Hotels: {len(hotels)}, Minpaku: {len(minpaku)}")

    # Assign wards to OSM hotels
    before = (hotels["ward"].isna() | (hotels["ward"] == "")).sum()
    hotels = assign_osm_wards(hotels, WARDS_PATH)
    after = (hotels["ward"].isna() | (hotels["ward"] == "")).sum()
    print(f"  OSM ward assignment: {before - after} hotels filled ({after} still missing)")

    # Extract ward for minpaku
    minpaku["ward"] = minpaku["address"].apply(extract_ward)

    # ============================================================
    # PASS 1: Permit <-> OSM matching (spatial + name)
    # ============================================================
    print(f"\n  Pass 1: Permit <-> OSM matching ({CANDIDATE_RADIUS}m radius)...")

    po_candidates = spatial_candidates(permits, hotels, CANDIDATE_RADIUS)
    print(f"    Spatial candidates: {len(po_candidates)}")

    po_pairs = []
    for src_idx, tgt_idx, dist in po_candidates:
        conf = permit_osm_confidence(permits.iloc[src_idx], hotels.iloc[tgt_idx], dist)
        po_pairs.append({
            "src_idx": src_idx, "tgt_idx": tgt_idx,
            "distance_m": dist, "confidence": conf,
        })

    po_matches = greedy_match(po_pairs)
    po_confirmed = [m for m in po_matches if m["confidence"] >= MATCH_THRESHOLD]
    po_tentative = [m for m in po_matches if TENTATIVE_THRESHOLD <= m["confidence"] < MATCH_THRESHOLD]

    matched_permit_po = {m["src_idx"] for m in po_matches if m["confidence"] >= TENTATIVE_THRESHOLD}
    matched_osm_po = {m["tgt_idx"] for m in po_matches if m["confidence"] >= TENTATIVE_THRESHOLD}

    print(f"    Confirmed matches: {len(po_confirmed)}")
    print(f"    Tentative matches: {len(po_tentative)}")
    print(f"    Unmatched OSM: {len(hotels) - len(matched_osm_po)}")
    print(f"    Unmatched permits: {len(permits) - len(matched_permit_po)}")

    # ============================================================
    # PASS 2: Permit <-> Minpaku matching (spatial + address)
    # ============================================================
    print(f"\n  Pass 2: Permit <-> Minpaku matching ({CANDIDATE_RADIUS}m radius)...")

    pm_candidates = spatial_candidates(permits, minpaku, CANDIDATE_RADIUS)
    print(f"    Spatial candidates: {len(pm_candidates)}")

    pm_pairs = []
    for src_idx, tgt_idx, dist in pm_candidates:
        conf = permit_minpaku_confidence(permits.iloc[src_idx], minpaku.iloc[tgt_idx], dist)
        pm_pairs.append({
            "src_idx": src_idx, "tgt_idx": tgt_idx,
            "distance_m": dist, "confidence": conf,
        })

    # NOT greedy — one permit can have multiple nearby minpaku
    pm_above_threshold = [p for p in pm_pairs if p["confidence"] >= TENTATIVE_THRESHOLD]
    matched_permit_pm = {p["src_idx"] for p in pm_above_threshold}
    matched_minpaku_pm = {p["tgt_idx"] for p in pm_above_threshold}

    # Detect minpaku clusters
    permit_cluster_counts = Counter(p["src_idx"] for p in pm_above_threshold)
    clusters = {idx: count for idx, count in permit_cluster_counts.items() if count >= 3}

    print(f"    Permits with nearby minpaku: {len(matched_permit_pm)}")
    print(f"    Minpaku near permits: {len(matched_minpaku_pm)}")
    print(f"    Minpaku clusters (3+): {len(clusters)}")

    # ============================================================
    # PASS 3: OSM <-> Minpaku matching (spatial only)
    # ============================================================
    print(f"\n  Pass 3: OSM <-> Minpaku matching ({CANDIDATE_RADIUS}m radius)...")

    om_candidates = spatial_candidates(hotels, minpaku, CANDIDATE_RADIUS)
    print(f"    Spatial candidates: {len(om_candidates)}")

    om_pairs = []
    for src_idx, tgt_idx, dist in om_candidates:
        conf = osm_minpaku_confidence(hotels.iloc[src_idx], minpaku.iloc[tgt_idx], dist)
        om_pairs.append({
            "src_idx": src_idx, "tgt_idx": tgt_idx,
            "distance_m": dist, "confidence": conf,
        })

    om_above = [p for p in om_pairs if p["confidence"] >= TENTATIVE_THRESHOLD]
    matched_osm_om = {p["src_idx"] for p in om_above}
    matched_minpaku_om = {p["tgt_idx"] for p in om_above}

    print(f"    OSM with nearby minpaku: {len(matched_osm_om)}")
    print(f"    Minpaku near OSM: {len(matched_minpaku_om)}")

    # ============================================================
    # Build unified output
    # ============================================================
    print(f"\n  Building unified cross-validation output...")

    # Index lookup for match results
    po_match_by_permit = {}
    po_match_by_osm = {}
    for m in po_matches:
        if m["confidence"] >= TENTATIVE_THRESHOLD:
            po_match_by_permit[m["src_idx"]] = m
            po_match_by_osm[m["tgt_idx"]] = m

    # Best pm match per minpaku (highest confidence)
    pm_best_by_minpaku = {}
    for p in pm_above_threshold:
        if p["tgt_idx"] not in pm_best_by_minpaku or p["confidence"] > pm_best_by_minpaku[p["tgt_idx"]]["confidence"]:
            pm_best_by_minpaku[p["tgt_idx"]] = p

    rows = []

    # --- Permits ---
    for idx in range(len(permits)):
        r = permits.iloc[idx]
        match_status = "unmatched"
        matched_source = ""
        matched_name = ""
        match_confidence = 0.0
        match_distance = -1
        disc_type = "none"
        disc_details = ""
        disc_severity = "none"

        m = po_match_by_permit.get(idx)
        if m:
            match_confidence = m["confidence"]
            match_distance = m["distance_m"]
            matched_source = "osm_hotel"
            matched_name = str(hotels.iloc[m["tgt_idx"]].get("name", "") or "")
            match_status = "matched" if m["confidence"] >= MATCH_THRESHOLD else "tentative"

            # Type mismatch check
            osm_type = str(hotels.iloc[m["tgt_idx"]].get("type", "") or "")
            permit_type = str(r.get("type_en", "") or "")
            compatible = TYPE_COMPAT.get((osm_type, permit_type), True)
            if not compatible:
                disc_type = "type_mismatch"
                disc_details = f"OSM: {osm_type}, Permit: {permit_type}"
                disc_severity = "medium"
        elif idx not in matched_permit_pm:
            disc_type = "unmatched_permit"
            permit_year = r.get("permit_year")
            if permit_year and int(permit_year) < 2000:
                disc_details = f"No OSM/minpaku presence (permit {permit_year}, possibly closed)"
                disc_severity = "low"
            else:
                disc_details = "No OSM/minpaku presence detected"
                disc_severity = "medium"

        # Cluster check
        if idx in clusters:
            disc_type = "minpaku_cluster"
            disc_details = f"{clusters[idx]} minpaku registrations within {CANDIDATE_RADIUS}m"
            disc_severity = "high" if clusters[idx] >= 5 else "medium"

        rows.append({
            "name": r.get("name", ""),
            "ward": r.get("ward", ""),
            "source": "permit",
            "facility_type": r.get("type_en", "other"),
            "year": r.get("permit_year"),
            "match_status": match_status,
            "matched_source": matched_source,
            "matched_name": matched_name,
            "match_confidence": match_confidence,
            "match_distance_m": match_distance,
            "disc_type": disc_type,
            "disc_details": disc_details,
            "disc_severity": disc_severity,
            "in_scenic": bool(r.get("in_scenic", False)),
            "zone_class": r.get("zone_class", "other"),
            "geometry": r.geometry,
        })

    # --- OSM Hotels ---
    for idx in range(len(hotels)):
        r = hotels.iloc[idx]
        match_status = "unmatched"
        matched_source = ""
        matched_name = ""
        match_confidence = 0.0
        match_distance = -1
        disc_type = "none"
        disc_details = ""
        disc_severity = "none"

        m = po_match_by_osm.get(idx)
        if m:
            match_confidence = m["confidence"]
            match_distance = m["distance_m"]
            matched_source = "permit"
            matched_name = str(permits.iloc[m["src_idx"]].get("name", "") or "")
            match_status = "matched" if m["confidence"] >= MATCH_THRESHOLD else "tentative"
        else:
            disc_type = "unmatched_osm"
            disc_details = "OSM hotel with no matching permit within 100m"
            disc_severity = "high"

        rows.append({
            "name": r.get("name", ""),
            "ward": r.get("ward", ""),
            "source": "osm_hotel",
            "facility_type": r.get("type", "hotel"),
            "year": None,
            "match_status": match_status,
            "matched_source": matched_source,
            "matched_name": matched_name,
            "match_confidence": match_confidence,
            "match_distance_m": match_distance,
            "disc_type": disc_type,
            "disc_details": disc_details,
            "disc_severity": disc_severity,
            "in_scenic": bool(r.get("in_scenic", False)),
            "zone_class": r.get("zone_class", "other"),
            "geometry": r.geometry,
        })

    # --- Minpaku ---
    for idx in range(len(minpaku)):
        r = minpaku.iloc[idx]
        match_status = "unmatched"
        matched_source = ""
        matched_name = ""
        match_confidence = 0.0
        match_distance = -1
        disc_type = "none"
        disc_details = ""
        disc_severity = "none"

        m = pm_best_by_minpaku.get(idx)
        if m:
            match_confidence = m["confidence"]
            match_distance = m["distance_m"]
            matched_source = "permit"
            matched_name = str(permits.iloc[m["src_idx"]].get("name", "") or "")
            match_status = "matched" if m["confidence"] >= MATCH_THRESHOLD else "tentative"

            # Regulatory lag check
            permit_year = permits.iloc[m["src_idx"]].get("permit_year")
            minpaku_year = r.get("year")
            if permit_year and minpaku_year:
                gap = abs(int(minpaku_year) - int(permit_year))
                if gap > 5:
                    disc_type = "regulatory_lag"
                    disc_details = f"Permit year {int(permit_year)}, minpaku reg {int(minpaku_year)} ({gap}yr gap)"
                    disc_severity = "medium"

        rows.append({
            "name": r.get("id", ""),
            "ward": extract_ward(r.get("address", "")),
            "source": "minpaku",
            "facility_type": "minpaku",
            "year": r.get("year"),
            "match_status": match_status,
            "matched_source": matched_source,
            "matched_name": matched_name,
            "match_confidence": match_confidence,
            "match_distance_m": match_distance,
            "disc_type": disc_type,
            "disc_details": disc_details,
            "disc_severity": disc_severity,
            "in_scenic": bool(r.get("in_scenic", False)),
            "zone_class": r.get("zone_class", "other"),
            "geometry": r.geometry,
        })

    facilities = gpd.GeoDataFrame(rows, crs="EPSG:4326")
    facilities["cv_id"] = range(len(facilities))

    # ============================================================
    # Print summary
    # ============================================================
    print(f"\n  Total facilities: {len(facilities)}")

    for status in ["matched", "tentative", "unmatched"]:
        n = (facilities["match_status"] == status).sum()
        print(f"    {status}: {n} ({100*n/len(facilities):.1f}%)")

    print(f"\n  Discrepancies:")
    for disc in ["unmatched_osm", "unmatched_permit", "type_mismatch",
                  "regulatory_lag", "minpaku_cluster", "none"]:
        n = (facilities["disc_type"] == disc).sum()
        if n > 0:
            print(f"    {disc}: {n}")

    print(f"\n  By ward:")
    for ward in WARDS:
        g = facilities[facilities["ward"] == ward]
        if len(g) == 0:
            continue
        matched = (g["match_status"] == "matched").sum()
        unmatched_osm = ((g["source"] == "osm_hotel") & (g["disc_type"] == "unmatched_osm")).sum()
        clusters_w = (g["disc_type"] == "minpaku_cluster").sum()
        print(f"    {ward} ({WARD_EN[ward]}): {len(g)} total, "
              f"{matched} matched, {unmatched_osm} unmatched OSM, "
              f"{clusters_w} clusters")

    # ============================================================
    # Save GeoJSON
    # ============================================================
    out_cols = ["cv_id", "name", "ward", "source", "facility_type", "year",
                "match_status", "matched_source", "matched_name",
                "match_confidence", "match_distance_m",
                "disc_type", "disc_details", "disc_severity",
                "in_scenic", "zone_class", "geometry"]
    output = facilities[out_cols].copy()
    output["year"] = output["year"].astype("Int64")
    output["match_confidence"] = output["match_confidence"].round(3)

    output.to_file(OUTPUT_GEOJSON, driver="GeoJSON")
    print(f"\n  Saved {len(output)} features to {OUTPUT_GEOJSON}")

    # ============================================================
    # Save JSON summary
    # ============================================================
    disc_counts = dict(facilities["disc_type"].value_counts())
    disc_counts = {k: int(v) for k, v in disc_counts.items()}

    ward_stats = {}
    for ward in WARDS:
        g = facilities[facilities["ward"] == ward]
        if len(g) == 0:
            continue
        ward_stats[ward] = {
            "name_en": WARD_EN[ward],
            "total": len(g),
            "matched": int((g["match_status"] == "matched").sum()),
            "tentative": int((g["match_status"] == "tentative").sum()),
            "unmatched": int((g["match_status"] == "unmatched").sum()),
            "unmatched_osm": int(((g["source"] == "osm_hotel") & (g["disc_type"] == "unmatched_osm")).sum()),
            "unmatched_permit": int((g["disc_type"] == "unmatched_permit").sum()),
            "type_mismatches": int((g["disc_type"] == "type_mismatch").sum()),
            "minpaku_clusters": int((g["disc_type"] == "minpaku_cluster").sum()),
            "regulatory_lag": int((g["disc_type"] == "regulatory_lag").sum()),
        }

    summary = {
        "methodology": "Cross-source validation (v1). Three pairwise matching passes with composite confidence scoring.",
        "parameters": {
            "candidate_radius_m": CANDIDATE_RADIUS,
            "match_threshold": MATCH_THRESHOLD,
            "tentative_threshold": TENTATIVE_THRESHOLD,
        },
        "dataset_sizes": {
            "permits": len(permits),
            "osm_hotels": len(hotels),
            "minpaku": len(minpaku),
            "total": len(facilities),
        },
        "match_summary": {
            "permit_osm_confirmed": len(po_confirmed),
            "permit_osm_tentative": len(po_tentative),
            "unmatched_osm": len(hotels) - len(matched_osm_po),
            "permits_with_nearby_minpaku": len(matched_permit_pm),
            "minpaku_near_permits": len(matched_minpaku_pm),
            "minpaku_clusters": len(clusters),
            "osm_with_nearby_minpaku": len(matched_osm_om),
        },
        "discrepancy_summary": disc_counts,
        "by_ward": ward_stats,
    }

    with open(OUTPUT_JSON, "w", encoding="utf-8") as f:
        json.dump(summary, f, ensure_ascii=False, indent=2)

    print(f"  Saved summary to {OUTPUT_JSON}")
    print("=" * 70)


if __name__ == "__main__":
    main()
