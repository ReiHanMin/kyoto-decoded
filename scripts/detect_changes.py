"""
Detect changes between pipeline runs by comparing data snapshots.

Compares the two most recent snapshots (or specified snapshots) across 6
categories: permits, OSM hotels, tourism POIs, strategic signals, risk
scores, and investment attractiveness.

Usage:
    python scripts/detect_changes.py                          # Latest vs previous
    python scripts/detect_changes.py --before ID --after ID   # Specific snapshots

Output: data/change_report.json
"""

import argparse
import csv
import json
import os
import sys
from datetime import datetime

sys.stdout.reconfigure(encoding="utf-8", line_buffering=True)

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(BASE_DIR, "scripts"))

from pipeline_config import (
    DATA_DIR, SNAPSHOTS_DIR, CHANGE_REPORT_PATH,
    WARDS, WARD_EN,
)
from snapshot_manager import get_latest_snapshot_id, get_previous_snapshot_id


# ---------------------------------------------------------------------------
# Significance thresholds
# ---------------------------------------------------------------------------
THRESHOLDS = {
    "composite_score_delta_min": 0.01,
    "saturation_delta_pct_min": 0.5,
    "risk_score_delta_min": 0.5,
    "attractiveness_delta_min": 2.0,
}


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
def load_json(path):
    """Load a JSON file, return None if missing."""
    if not os.path.isfile(path):
        return None
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def load_csv_rows(path):
    """Load a CSV file as a list of dicts, return [] if missing."""
    if not os.path.isfile(path):
        return []
    with open(path, "r", encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def load_geojson_features(path):
    """Load GeoJSON features list, return [] if missing."""
    data = load_json(path)
    if data and "features" in data:
        return data["features"]
    return []


def snap_path(snapshot_id, filename):
    """Return full path to a file within a snapshot directory."""
    return os.path.join(SNAPSHOTS_DIR, snapshot_id, filename)


def delta(a, b):
    """Compute b - a, handling None."""
    if a is None or b is None:
        return None
    return round(b - a, 4)


def pct_change(a, b):
    """Percentage change from a to b."""
    if not a:
        return None
    return round(100 * (b - a) / a, 2)


# ---------------------------------------------------------------------------
# Permit change detection
# ---------------------------------------------------------------------------
def make_permit_key(row):
    """Create a composite key for a permit row."""
    return (
        row.get("name", "").strip(),
        row.get("ward", "").strip(),
        row.get("address", "").strip(),
        row.get("permit_date", "").strip(),
    )


def detect_permit_changes(before_id, after_id):
    """Compare hotel_permits.csv between snapshots."""
    before_rows = load_csv_rows(snap_path(before_id, "hotel_permits.csv"))
    after_rows = load_csv_rows(snap_path(after_id, "hotel_permits.csv"))

    before_keys = {make_permit_key(r): r for r in before_rows}
    after_keys = {make_permit_key(r): r for r in after_rows}

    added_keys = set(after_keys.keys()) - set(before_keys.keys())
    removed_keys = set(before_keys.keys()) - set(after_keys.keys())

    new_permits = []
    for key in sorted(added_keys):
        row = after_keys[key]
        new_permits.append({
            "name": row.get("name", ""),
            "ward": row.get("ward", ""),
            "ward_en": WARD_EN.get(row.get("ward", ""), ""),
            "type": row.get("type", ""),
            "permit_date": row.get("permit_date", ""),
            "address": row.get("address", ""),
        })

    removed_permits = []
    for key in sorted(removed_keys):
        row = before_keys[key]
        removed_permits.append({
            "name": row.get("name", ""),
            "ward": row.get("ward", ""),
            "ward_en": WARD_EN.get(row.get("ward", ""), ""),
            "type": row.get("type", ""),
        })

    # Aggregate by ward
    by_ward = {}
    for ward in WARDS:
        added_w = [p for p in new_permits if p["ward"] == ward]
        removed_w = [p for p in removed_permits if p["ward"] == ward]
        if added_w or removed_w:
            by_ward[ward] = {
                "ward_en": WARD_EN.get(ward, ""),
                "added": len(added_w),
                "removed": len(removed_w),
                "net": len(added_w) - len(removed_w),
            }

    # Aggregate by type
    by_type = {}
    for p in new_permits:
        t = p["type"]
        by_type.setdefault(t, {"added": 0, "removed": 0})
        by_type[t]["added"] += 1
    for p in removed_permits:
        t = p["type"]
        by_type.setdefault(t, {"added": 0, "removed": 0})
        by_type[t]["removed"] += 1

    return {
        "total_before": len(before_rows),
        "total_after": len(after_rows),
        "net_change": len(after_rows) - len(before_rows),
        "new_permits": new_permits,
        "removed_permits": removed_permits,
        "by_ward": by_ward,
        "by_type": by_type,
    }


# ---------------------------------------------------------------------------
# OSM hotel change detection
# ---------------------------------------------------------------------------
def detect_hotel_changes(before_id, after_id):
    """Compare hotels.geojson between snapshots using osm_id."""
    before_feats = load_geojson_features(snap_path(before_id, "hotels.geojson"))
    after_feats = load_geojson_features(snap_path(after_id, "hotels.geojson"))

    before_map = {f["properties"]["osm_id"]: f for f in before_feats
                  if f.get("properties", {}).get("osm_id")}
    after_map = {f["properties"]["osm_id"]: f for f in after_feats
                 if f.get("properties", {}).get("osm_id")}

    added_ids = set(after_map.keys()) - set(before_map.keys())
    removed_ids = set(before_map.keys()) - set(after_map.keys())
    common_ids = set(before_map.keys()) & set(after_map.keys())

    new_hotels = []
    for oid in sorted(added_ids):
        props = after_map[oid]["properties"]
        new_hotels.append({
            "osm_id": oid,
            "name": props.get("name", ""),
            "name_en": props.get("name_en", ""),
            "type": props.get("type", ""),
        })

    removed_hotels = []
    for oid in sorted(removed_ids):
        props = before_map[oid]["properties"]
        removed_hotels.append({
            "osm_id": oid,
            "name": props.get("name", ""),
            "type": props.get("type", ""),
        })

    modified_hotels = []
    compare_fields = ["name", "type", "rooms"]
    for oid in common_ids:
        bp = before_map[oid]["properties"]
        ap = after_map[oid]["properties"]
        changes = {}
        for field in compare_fields:
            bv = bp.get(field)
            av = ap.get(field)
            if bv != av:
                changes[field] = {"before": bv, "after": av}
        if changes:
            modified_hotels.append({
                "osm_id": oid,
                "name": ap.get("name", ""),
                "changes": changes,
            })

    return {
        "total_before": len(before_feats),
        "total_after": len(after_feats),
        "net_change": len(after_feats) - len(before_feats),
        "new_hotels": new_hotels,
        "removed_hotels": removed_hotels,
        "modified_hotels": modified_hotels,
    }


# ---------------------------------------------------------------------------
# Tourism POI change detection
# ---------------------------------------------------------------------------
def detect_poi_changes(before_id, after_id):
    """Compare tourism_pois.geojson between snapshots."""
    before_feats = load_geojson_features(snap_path(before_id, "tourism_pois.geojson"))
    after_feats = load_geojson_features(snap_path(after_id, "tourism_pois.geojson"))

    before_ids = {f["properties"].get("osm_id") for f in before_feats
                  if f.get("properties", {}).get("osm_id")}
    after_ids = {f["properties"].get("osm_id") for f in after_feats
                 if f.get("properties", {}).get("osm_id")}

    return {
        "total_before": len(before_feats),
        "total_after": len(after_feats),
        "net_change": len(after_feats) - len(before_feats),
        "added": len(after_ids - before_ids),
        "removed": len(before_ids - after_ids),
    }


# ---------------------------------------------------------------------------
# Strategic signals change detection
# ---------------------------------------------------------------------------
def detect_signal_changes(before_id, after_id):
    """Compare strategic_signals.json between snapshots."""
    before = load_json(snap_path(before_id, "strategic_signals.json"))
    after = load_json(snap_path(after_id, "strategic_signals.json"))

    if not before or not after:
        return {"error": "Missing signals data"}

    # City totals
    bt = before.get("city_totals", {})
    at = after.get("city_totals", {})
    city_totals = {}
    for key in ["total_facilities", "friction_pct", "growth_ratio", "kani_dominance_pct"]:
        city_totals[key] = {
            "before": bt.get(key),
            "after": at.get(key),
            "delta": delta(bt.get(key), at.get(key)),
        }

    # Ward-level changes
    ward_changes = {}
    alert_level_changes = []
    significant_shifts = []

    for ward in WARDS:
        bw = before.get("wards", {}).get(ward, {})
        aw = after.get("wards", {}).get(ward, {})
        if not bw or not aw:
            continue

        ward_en = WARD_EN.get(ward, "")
        changes = {}

        # Composite score
        bc = bw.get("composite_score")
        ac = aw.get("composite_score")
        d = delta(bc, ac)
        if d is not None and abs(d) >= THRESHOLDS["composite_score_delta_min"]:
            changes["composite_score"] = {"before": bc, "after": ac, "delta": d}
            significant_shifts.append({
                "ward": ward,
                "ward_en": ward_en,
                "metric": "composite_score",
                "delta": d,
                "pct_change": pct_change(bc, ac),
            })

        # Alert level
        ba = bw.get("alert_level")
        aa = aw.get("alert_level")
        if ba != aa:
            changes["alert_level"] = {"before": ba, "after": aa}
            alert_level_changes.append({
                "ward": ward,
                "ward_en": ward_en,
                "before": ba,
                "after": aa,
            })

        # Saturation total
        bs = bw.get("saturation", {}).get("total")
        as_ = aw.get("saturation", {}).get("total")
        d = delta(bs, as_)
        if d is not None and abs(d) >= 1:
            changes["saturation_total"] = {"before": bs, "after": as_, "delta": d}

        # Friction
        bf = bw.get("friction", {}).get("all_pct")
        af = aw.get("friction", {}).get("all_pct")
        d = delta(bf, af)
        if d is not None and abs(d) >= THRESHOLDS["saturation_delta_pct_min"]:
            changes["friction_pct"] = {"before": bf, "after": af, "delta": d}

        if changes:
            ward_changes[ward] = changes

    return {
        "city_totals": city_totals,
        "wards": ward_changes,
        "alert_level_changes": alert_level_changes,
        "significant_metric_shifts": significant_shifts,
    }


# ---------------------------------------------------------------------------
# Risk score change detection
# ---------------------------------------------------------------------------
def detect_risk_changes(before_id, after_id):
    """Compare risk_scores.json between snapshots."""
    before = load_json(snap_path(before_id, "risk_scores.json"))
    after = load_json(snap_path(after_id, "risk_scores.json"))

    if not before or not after:
        return {"error": "Missing risk data"}

    bs = before.get("city_summary", {})
    as_ = after.get("city_summary", {})

    city = {}
    for key in ["mean_risk", "high_risk_count", "total_facilities"]:
        city[key] = {
            "before": bs.get(key),
            "after": as_.get(key),
            "delta": delta(bs.get(key), as_.get(key)),
        }

    ward_changes = {}
    for ward in WARDS:
        bw = before.get("by_ward", {}).get(ward, {})
        aw = after.get("by_ward", {}).get(ward, {})
        if not bw or not aw:
            continue

        d = delta(bw.get("mean_risk"), aw.get("mean_risk"))
        if d is not None and abs(d) >= THRESHOLDS["risk_score_delta_min"]:
            ward_changes[ward] = {
                "ward_en": WARD_EN.get(ward, ""),
                "mean_risk": {
                    "before": bw.get("mean_risk"),
                    "after": aw.get("mean_risk"),
                    "delta": d,
                },
                "top_factor": {
                    "before": bw.get("top_factor"),
                    "after": aw.get("top_factor"),
                },
            }

    return {
        "city_summary": city,
        "ward_changes": ward_changes,
    }


# ---------------------------------------------------------------------------
# Investment attractiveness change detection
# ---------------------------------------------------------------------------
def detect_attractiveness_changes(before_id, after_id):
    """Compare revpar_model.json attractiveness scores between snapshots."""
    before = load_json(snap_path(before_id, "revpar_model.json"))
    after = load_json(snap_path(after_id, "revpar_model.json"))

    if not before or not after:
        return {"error": "Missing RevPAR model data"}

    # Build rankings
    def build_ranking(data):
        ranking = []
        for ward in WARDS:
            w = data.get("by_ward", {}).get(ward, {})
            if w:
                ranking.append({
                    "ward": ward,
                    "ward_en": WARD_EN.get(ward, ""),
                    "score": w.get("attractiveness_score", 0),
                    "label": w.get("attractiveness_label", ""),
                })
        ranking.sort(key=lambda x: x["score"], reverse=True)
        return ranking

    before_ranking = build_ranking(before)
    after_ranking = build_ranking(after)

    # Build rank maps
    before_rank = {r["ward"]: i + 1 for i, r in enumerate(before_ranking)}
    after_rank = {r["ward"]: i + 1 for i, r in enumerate(after_ranking)}

    # Detect changes
    ranking_changes = []
    label_changes = []
    score_shifts = {}

    for ward in WARDS:
        bw = before.get("by_ward", {}).get(ward, {})
        aw = after.get("by_ward", {}).get(ward, {})
        if not bw or not aw:
            continue

        bs = bw.get("attractiveness_score", 0)
        as_ = aw.get("attractiveness_score", 0)
        d = delta(bs, as_)

        if d is not None and abs(d) >= THRESHOLDS["attractiveness_delta_min"]:
            score_shifts[ward] = {
                "ward_en": WARD_EN.get(ward, ""),
                "before": bs,
                "after": as_,
                "delta": d,
            }

        bl = bw.get("attractiveness_label", "")
        al = aw.get("attractiveness_label", "")
        if bl != al:
            label_changes.append({
                "ward": ward,
                "ward_en": WARD_EN.get(ward, ""),
                "before": bl,
                "after": al,
            })

        br = before_rank.get(ward, 0)
        ar = after_rank.get(ward, 0)
        if br != ar:
            ranking_changes.append({
                "ward": ward,
                "ward_en": WARD_EN.get(ward, ""),
                "before_rank": br,
                "after_rank": ar,
                "direction": "up" if ar < br else "down",
            })

    # City-level
    bm = before.get("city_summary", {}).get("mean_attractiveness")
    am = after.get("city_summary", {}).get("mean_attractiveness")

    return {
        "city_mean": {"before": bm, "after": am, "delta": delta(bm, am)},
        "ranking_changes": ranking_changes,
        "label_changes": label_changes,
        "score_shifts": score_shifts,
    }


# ---------------------------------------------------------------------------
# Baseline report (first run)
# ---------------------------------------------------------------------------
def generate_baseline_report(snapshot_id):
    """Generate a baseline report when no previous snapshot exists."""
    permits = load_csv_rows(snap_path(snapshot_id, "hotel_permits.csv"))
    hotels = load_geojson_features(snap_path(snapshot_id, "hotels.geojson"))
    pois = load_geojson_features(snap_path(snapshot_id, "tourism_pois.geojson"))
    signals = load_json(snap_path(snapshot_id, "strategic_signals.json"))
    risk = load_json(snap_path(snapshot_id, "risk_scores.json"))
    revpar = load_json(snap_path(snapshot_id, "revpar_model.json"))

    report = {
        "report_id": snapshot_id,
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "pipeline_version": "1.0",
        "is_baseline": True,
        "comparison": {
            "before_snapshot": None,
            "after_snapshot": snapshot_id,
            "days_between": 0,
        },
        "summary": {
            "total_changes": 0,
            "significance": "baseline",
            "top_changes": ["Baseline report — first pipeline run, no comparison available"],
        },
        "permits": {
            "total": len(permits),
            "note": "Baseline — no comparison",
        },
        "hotels_osm": {
            "total": len(hotels),
            "note": "Baseline — no comparison",
        },
        "tourism_pois": {
            "total": len(pois),
            "note": "Baseline — no comparison",
        },
        "signals": {
            "city_totals": signals.get("city_totals", {}) if signals else {},
            "note": "Baseline — absolute values, no deltas",
        },
        "risk": {
            "city_summary": risk.get("city_summary", {}) if risk else {},
            "note": "Baseline — absolute values, no deltas",
        },
        "attractiveness": {
            "city_mean": revpar.get("city_summary", {}).get("mean_attractiveness") if revpar else None,
            "note": "Baseline — absolute values, no deltas",
        },
    }

    return report


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------
def run_detection(before_id, after_id):
    """Run all change detection categories and produce report."""
    print("=" * 70)
    print("KYOTO DECODED — CHANGE DETECTION")
    print("=" * 70)

    # Baseline check
    if before_id is None:
        print(f"  No previous snapshot — generating baseline report")
        if after_id is None:
            after_id = get_latest_snapshot_id()
        if after_id is None:
            print("  ERROR: No snapshots found at all.")
            return
        report = generate_baseline_report(after_id)
    else:
        print(f"  Before: {before_id}")
        print(f"  After:  {after_id}")

        # Calculate days between
        try:
            t1 = datetime.strptime(before_id, "%Y-%m-%dT%H-%M-%S")
            t2 = datetime.strptime(after_id, "%Y-%m-%dT%H-%M-%S")
            days_between = (t2 - t1).days
        except ValueError:
            days_between = None

        print("\n  Detecting permit changes...")
        permits = detect_permit_changes(before_id, after_id)
        print(f"    Permits: {permits['net_change']:+d} net ({len(permits['new_permits'])} new, {len(permits['removed_permits'])} removed)")

        print("  Detecting OSM hotel changes...")
        hotels = detect_hotel_changes(before_id, after_id)
        print(f"    Hotels: {hotels['net_change']:+d} net ({len(hotels['new_hotels'])} new, {len(hotels['modified_hotels'])} modified)")

        print("  Detecting tourism POI changes...")
        pois = detect_poi_changes(before_id, after_id)
        print(f"    POIs: {pois['net_change']:+d} net")

        print("  Detecting signal changes...")
        signals = detect_signal_changes(before_id, after_id)
        alert_changes = signals.get("alert_level_changes", [])
        sig_shifts = signals.get("significant_metric_shifts", [])
        print(f"    Alert level changes: {len(alert_changes)}, significant shifts: {len(sig_shifts)}")

        print("  Detecting risk score changes...")
        risk = detect_risk_changes(before_id, after_id)
        ward_risk_changes = risk.get("ward_changes", {})
        print(f"    Wards with risk shifts: {len(ward_risk_changes)}")

        print("  Detecting attractiveness changes...")
        attract = detect_attractiveness_changes(before_id, after_id)
        rank_changes = attract.get("ranking_changes", [])
        label_changes = attract.get("label_changes", [])
        print(f"    Ranking changes: {len(rank_changes)}, label changes: {len(label_changes)}")

        # Build top changes summary
        total_changes = (
            abs(permits["net_change"]) +
            abs(hotels["net_change"]) +
            abs(pois["net_change"]) +
            len(alert_changes) +
            len(sig_shifts) +
            len(rank_changes)
        )

        top_changes = []
        if permits["net_change"] != 0:
            top_changes.append(f"{permits['net_change']:+d} permits net change")
        if hotels["net_change"] != 0:
            top_changes.append(f"{hotels['net_change']:+d} OSM hotels net change")
        for ac in alert_changes:
            top_changes.append(
                f"{ac['ward_en']} alert level: {ac['before']} -> {ac['after']}"
            )

        if total_changes > 20:
            significance = "high"
        elif total_changes > 5:
            significance = "moderate"
        elif total_changes > 0:
            significance = "low"
        else:
            significance = "none"

        report = {
            "report_id": after_id,
            "generated_at": datetime.now().isoformat(timespec="seconds"),
            "pipeline_version": "1.0",
            "is_baseline": False,
            "comparison": {
                "before_snapshot": before_id,
                "after_snapshot": after_id,
                "days_between": days_between,
            },
            "summary": {
                "total_changes": total_changes,
                "significance": significance,
                "top_changes": top_changes[:5],
            },
            "permits": permits,
            "hotels_osm": hotels,
            "tourism_pois": pois,
            "signals": signals,
            "risk": risk,
            "attractiveness": attract,
        }

    # Write report
    with open(CHANGE_REPORT_PATH, "w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=2)

    print(f"\n  Change report written to {CHANGE_REPORT_PATH}")
    print(f"  Significance: {report['summary']['significance'].upper()}")
    print("=" * 70)


def main():
    parser = argparse.ArgumentParser(
        description="Kyoto Decoded change detection"
    )
    parser.add_argument("--before", help="Before snapshot ID")
    parser.add_argument("--after", help="After snapshot ID")
    args = parser.parse_args()

    if args.before and args.after:
        run_detection(args.before, args.after)
    else:
        # Use most recent two snapshots
        latest = get_latest_snapshot_id()
        previous = get_previous_snapshot_id()
        run_detection(previous, latest)


if __name__ == "__main__":
    main()
