"""
Build longitudinal trend report from historical data snapshots.

Reads all available snapshots, extracts key metrics per ward per period,
and computes trend lines. Requires 3+ snapshots for trend computation;
with fewer, outputs current values with "insufficient_data" status.

Usage:
    python scripts/build_longitudinal.py
    python scripts/build_longitudinal.py --max-snapshots 6

Output: data/longitudinal_report.json
"""

import csv
import json
import os
import sys
from datetime import datetime

sys.stdout.reconfigure(encoding="utf-8", line_buffering=True)

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(BASE_DIR, "scripts"))

from pipeline_config import DATA_DIR, SNAPSHOTS_DIR, WARDS, WARD_EN

OUTPUT_PATH = os.path.join(DATA_DIR, "longitudinal_report.json")


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
def load_json(path):
    """Load a JSON file, return None if missing or invalid."""
    if not os.path.isfile(path):
        return None
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except (json.JSONDecodeError, OSError):
        return None


def count_csv_rows_by_ward(path):
    """Count permit rows per ward from hotel_permits.csv."""
    counts = {w: 0 for w in WARDS}
    if not os.path.isfile(path):
        return counts
    try:
        with open(path, "r", encoding="utf-8") as f:
            reader = csv.DictReader(f)
            for row in reader:
                ward = row.get("ward", "")
                if ward in counts:
                    counts[ward] += 1
    except (OSError, csv.Error):
        pass
    return counts


def simple_linear_regression(values):
    """Compute slope and direction from a list of numeric values.

    Uses least-squares: slope = sum((x-xbar)(y-ybar)) / sum((x-xbar)^2)
    No numpy dependency.
    """
    n = len(values)
    if n < 2:
        return {"direction": "insufficient_data", "slope": 0, "consistency": 0}

    x_bar = (n - 1) / 2
    y_bar = sum(values) / n

    numerator = sum((i - x_bar) * (v - y_bar) for i, v in enumerate(values))
    denominator = sum((i - x_bar) ** 2 for i in range(n))

    if denominator == 0:
        slope = 0
    else:
        slope = numerator / denominator

    # Direction classification
    if n < 3:
        direction = "insufficient_data"
    elif abs(slope) < 0.001:
        direction = "stable"
    elif slope > 0:
        direction = "improving"
    else:
        direction = "declining"

    # Consistency: fraction of sequential changes matching overall direction
    if n < 3:
        consistency = 0
    else:
        changes = [values[i] - values[i - 1] for i in range(1, n)]
        if slope > 0:
            consistent = sum(1 for c in changes if c > 0)
        elif slope < 0:
            consistent = sum(1 for c in changes if c < 0)
        else:
            consistent = sum(1 for c in changes if abs(c) < 0.001)
        consistency = round(consistent / len(changes), 2)

    return {
        "direction": direction,
        "slope": round(slope, 4),
        "consistency": consistency,
    }


# ---------------------------------------------------------------------------
# Snapshot data extraction
# ---------------------------------------------------------------------------
def extract_snapshot_metrics(snapshot_id):
    """Extract key metrics from a single snapshot."""
    snap_dir = os.path.join(SNAPSHOTS_DIR, snapshot_id)

    signals = load_json(os.path.join(snap_dir, "strategic_signals.json"))
    risk = load_json(os.path.join(snap_dir, "risk_scores.json"))
    revpar = load_json(os.path.join(snap_dir, "revpar_model.json"))

    permits_path = os.path.join(snap_dir, "hotel_permits.csv")
    permit_counts = count_csv_rows_by_ward(permits_path)

    # Parse snapshot timestamp
    try:
        ts = datetime.strptime(snapshot_id.replace("T", " ").replace("-", " ", 2)
                                .replace("-", ":"), "%Y %m %d %H:%M:%S")
        timestamp = ts.isoformat(timespec="seconds")
    except (ValueError, IndexError):
        timestamp = snapshot_id

    # City-level metrics
    city = {}
    if signals:
        ct = signals.get("city_totals", {})
        city["total_facilities"] = ct.get("total_facilities")
    if risk:
        cs = risk.get("city_summary", {})
        city["mean_risk"] = cs.get("mean_risk")

    # Ward-level metrics
    wards = {}
    for ward in WARDS:
        ward_data = {}

        if signals:
            ws = signals.get("wards", {}).get(ward, {})
            ward_data["total_facilities"] = ws.get("saturation", {}).get("total")
            ward_data["composite_score"] = ws.get("composite_score")
            ward_data["alert_level"] = ws.get("alert_level")

        if risk:
            wr = risk.get("by_ward", {}).get(ward, {})
            ward_data["mean_risk"] = wr.get("mean_risk")

        if revpar:
            wrv = revpar.get("by_ward", {}).get(ward, {})
            ward_data["attractiveness_score"] = wrv.get("attractiveness_score")

        ward_data["permit_count"] = permit_counts.get(ward, 0)

        wards[ward] = ward_data

    return {
        "snapshot_id": snapshot_id,
        "timestamp": timestamp,
        "city": city,
        "wards": wards,
    }


# ---------------------------------------------------------------------------
# Trend computation
# ---------------------------------------------------------------------------
def compute_trends(snapshots_data):
    """Compute trends across multiple snapshots."""
    n = len(snapshots_data)

    # City-level trends
    city_metrics = ["total_facilities", "mean_risk"]
    city_trends = {}
    for metric in city_metrics:
        values = [s["city"].get(metric) for s in snapshots_data]
        non_null = [v for v in values if v is not None]
        if len(non_null) >= 2:
            trend = simple_linear_regression(non_null)
            trend["values"] = non_null
            trend["data_points"] = len(non_null)
        else:
            trend = {"direction": "insufficient_data", "slope": 0,
                     "consistency": 0, "values": non_null, "data_points": len(non_null)}
        city_trends[metric] = trend

    # Ward-level trends
    ward_metrics = ["total_facilities", "composite_score", "mean_risk",
                    "attractiveness_score", "permit_count"]
    ward_trends = {}
    for ward in WARDS:
        ward_trend = {}
        for metric in ward_metrics:
            values = [s["wards"].get(ward, {}).get(metric) for s in snapshots_data]
            non_null = [v for v in values if v is not None]
            if len(non_null) >= 2:
                trend = simple_linear_regression(non_null)
                trend["values"] = non_null
                trend["data_points"] = len(non_null)
            else:
                trend = {"direction": "insufficient_data", "slope": 0,
                         "consistency": 0, "values": non_null,
                         "data_points": len(non_null)}
            ward_trend[metric] = trend
        ward_trends[ward] = ward_trend

    return city_trends, ward_trends


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------
def main():
    import argparse

    parser = argparse.ArgumentParser(
        description="Build longitudinal trend report from snapshots"
    )
    parser.add_argument("--max-snapshots", type=int, default=12,
                        help="Maximum number of snapshots to analyze (default: 12)")
    args = parser.parse_args()

    print("=" * 70)
    print("KYOTO DECODED — LONGITUDINAL TREND ANALYSIS")
    print("=" * 70)

    # Get available snapshots
    from snapshot_manager import get_snapshot_ids
    snapshot_ids = get_snapshot_ids(args.max_snapshots)

    if not snapshot_ids:
        print("  No snapshots found. Run the pipeline first.")
        output = {
            "generated_at": datetime.now().isoformat(timespec="seconds"),
            "status": "no_data",
            "snapshots_analyzed": 0,
        }
        with open(OUTPUT_PATH, "w", encoding="utf-8") as f:
            json.dump(output, f, ensure_ascii=False, indent=2)
        print(f"  Saved empty report to {OUTPUT_PATH}")
        print("=" * 70)
        return

    # Reverse to chronological order (oldest first)
    snapshot_ids = list(reversed(snapshot_ids))

    print(f"  Snapshots available: {len(snapshot_ids)}")
    print(f"  Range: {snapshot_ids[0]} → {snapshot_ids[-1]}")

    # Extract metrics from each snapshot
    print("\n  Extracting metrics from snapshots...")
    snapshots_data = []
    for sid in snapshot_ids:
        data = extract_snapshot_metrics(sid)
        snapshots_data.append(data)
        city_fac = data["city"].get("total_facilities", "?")
        print(f"    {sid}: {city_fac} facilities")

    # Compute period span
    try:
        first_ts = datetime.strptime(
            snapshot_ids[0].replace("T", " ").replace("-", " ", 2)
            .replace("-", ":"), "%Y %m %d %H:%M:%S"
        )
        last_ts = datetime.strptime(
            snapshot_ids[-1].replace("T", " ").replace("-", " ", 2)
            .replace("-", ":"), "%Y %m %d %H:%M:%S"
        )
        period_span_days = (last_ts - first_ts).days
    except (ValueError, IndexError):
        period_span_days = 0

    # Determine status
    n = len(snapshots_data)
    if n < 3:
        status = "insufficient_data"
        print(f"\n  Status: INSUFFICIENT DATA ({n} snapshots, need 3+ for trends)")
    else:
        status = "complete"
        print(f"\n  Status: COMPLETE ({n} snapshots over {period_span_days} days)")

    # Compute trends
    print("  Computing trends...")
    city_trends, ward_trends = compute_trends(snapshots_data)

    # Build output
    output = {
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "status": status,
        "snapshots_analyzed": n,
        "period_span_days": period_span_days,
        "snapshot_ids": snapshot_ids,
        "city_trends": city_trends,
        "ward_trends": {
            ward: {
                "name_en": WARD_EN.get(ward, ward),
                **trends,
            }
            for ward, trends in ward_trends.items()
        },
    }

    # Print summary
    if status == "complete":
        print("\n  City-wide trends:")
        for metric, trend in city_trends.items():
            print(f"    {metric}: {trend['direction']} "
                  f"(slope={trend['slope']}, consistency={trend['consistency']})")

        print("\n  Ward trend summary:")
        print(f"  {'Ward':<12} {'Facilities':>11} {'Composite':>10} {'Attract.':>10} {'Risk':>10}")
        print(f"  {'-'*12} {'-'*11} {'-'*10} {'-'*10} {'-'*10}")
        for ward in WARDS:
            wt = ward_trends[ward]
            fac = wt["total_facilities"]["direction"][:6]
            comp = wt["composite_score"]["direction"][:6]
            attr = wt["attractiveness_score"]["direction"][:6]
            risk = wt["mean_risk"]["direction"][:6]
            print(f"  {WARD_EN.get(ward, ward):<12} {fac:>11} {comp:>10} {attr:>10} {risk:>10}")

    with open(OUTPUT_PATH, "w", encoding="utf-8") as f:
        json.dump(output, f, ensure_ascii=False, indent=2)

    print(f"\n  Saved to {OUTPUT_PATH}")
    print("=" * 70)


if __name__ == "__main__":
    main()
