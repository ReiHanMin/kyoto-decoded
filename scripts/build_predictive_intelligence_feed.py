"""
Build predictive intelligence feed for Kyoto accommodation supply awareness.

Combines:
  - construction starts pipeline
  - municipal planning / zoning / approvals feed
  - tourism demand signal
  - market proxy sentiment
  - existing ward-level strategic and risk signals

Outputs headline metrics:
  - future_supply_pressure_score
  - saturation_forecast_index
  - regulatory_tightening_probability

Output:
  data/predictive_intelligence_feed.json
"""

import json
import os
import sys
from datetime import datetime

sys.stdout.reconfigure(encoding="utf-8", line_buffering=True)

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA_DIR = os.path.join(BASE_DIR, "data")

PATHS = {
    "construction": os.path.join(DATA_DIR, "construction_pipeline_index.json"),
    "tourism": os.path.join(DATA_DIR, "tourism_capacity_timeseries.json"),
    "municipal": os.path.join(DATA_DIR, "municipal_planning_feed.json"),
    "reins": os.path.join(DATA_DIR, "reins_market_proxy.json"),
    "signals": os.path.join(DATA_DIR, "strategic_signals.json"),
    "risk": os.path.join(DATA_DIR, "risk_scores.json"),
    "revpar": os.path.join(DATA_DIR, "revpar_model.json"),
    "scenario": os.path.join(DATA_DIR, "scenario_projections.json"),
    "rakuten": os.path.join(DATA_DIR, "rakuten_prices.json"),
}
OUTPUT_PATH = os.path.join(DATA_DIR, "predictive_intelligence_feed.json")


def load_json(path):
    if not os.path.isfile(path):
        return None
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except (OSError, json.JSONDecodeError):
        return None


def clamp01(v):
    return max(0.0, min(1.0, float(v)))


def get_latest_pipeline_idx(construction):
    rows = construction.get("construction_pipeline_index", []) if construction else []
    if not rows:
        return 0.5, None
    r = rows[-1]
    return clamp01((r.get("construction_pipeline_index", 50.0) or 50.0) / 100.0), r.get("period")


def get_latest_demand_signal(tourism):
    rows = tourism.get("series", []) if tourism else []
    if not rows:
        return 0.5, None
    r = rows[-1]
    return clamp01(r.get("demand_signal", 0.5) or 0.5), r.get("period")


def municipal_pressure_by_ward(municipal):
    entries = municipal.get("entries", []) if municipal else []
    by_ward = {}
    by_ward_zoning = {}
    for e in entries:
        w = e.get("location")
        if not w:
            continue
        by_ward[w] = by_ward.get(w, 0) + 1
        if e.get("project_type") == "zoning_update":
            by_ward_zoning[w] = by_ward_zoning.get(w, 0) + 1
    return by_ward, by_ward_zoning


def reins_sentiment_by_ward(reins):
    rows = reins.get("by_ward_proxy", []) if reins else []
    return {r.get("ward"): clamp01(r.get("investor_sentiment", 0.5)) for r in rows if r.get("ward")}


def compute_metrics():
    construction = load_json(PATHS["construction"]) or {}
    tourism = load_json(PATHS["tourism"]) or {}
    municipal = load_json(PATHS["municipal"]) or {}
    reins = load_json(PATHS["reins"]) or {}
    signals = load_json(PATHS["signals"]) or {}
    risk = load_json(PATHS["risk"]) or {}
    revpar = load_json(PATHS["revpar"]) or {}
    scenario = load_json(PATHS["scenario"]) or {}

    wards_data = signals.get("wards", {})
    risk_by_ward = risk.get("by_ward", {})
    revpar_by_ward = revpar.get("by_ward", {})
    baseline = scenario.get("scenarios", {}).get("baseline", {}).get("wards", {})

    pipeline_idx, pipeline_period = get_latest_pipeline_idx(construction)
    demand_signal, demand_period = get_latest_demand_signal(tourism)
    muni_counts, muni_zoning = municipal_pressure_by_ward(municipal)
    sentiment = reins_sentiment_by_ward(reins)

    wards_out = {}
    hotspot_supply = []
    hotspot_demand = []
    hotspot_regulatory = []

    for ward, ws in wards_data.items():
        growth_ratio = float(ws.get("growth", {}).get("ratio", 0.0) or 0.0)
        friction = float(ws.get("friction", {}).get("all_pct", 0.0) or 0.0) / 100.0
        total_fac = float(ws.get("saturation", {}).get("total", 0.0) or 0.0)
        comp_score = float(ws.get("composite_score", 0.5) or 0.5)

        rw = risk_by_ward.get(ward, {})
        mean_risk = float(rw.get("mean_risk", 55.0) or 55.0) / 100.0
        high_risk_share = float(rw.get("high_pct", 0.0) or 0.0) / 100.0

        rv = revpar_by_ward.get(ward, {})
        attr = float(rv.get("attractiveness_score", 55.0) or 55.0) / 100.0
        adr = float(rv.get("adr_estimate", 15000.0) or 15000.0)

        sc = baseline.get(ward, {})
        projected_change = float(sc.get("change_pct", 0.0) or 0.0)

        ward_muni = min(1.0, muni_counts.get(ward, 0) / 12.0)
        ward_zoning = min(1.0, muni_zoning.get(ward, 0) / 4.0)
        ward_sentiment = sentiment.get(ward, 0.5)

        # A) Supply pipeline indicator
        future_supply_pressure_score = clamp01(
            0.34 * pipeline_idx
            + 0.24 * min(growth_ratio / 1.2, 1.0)
            + 0.18 * ward_muni
            + 0.14 * ward_zoning
            + 0.10 * clamp01(0.5 + projected_change / 40.0)
        )

        # B) Demand-supply imbalance / saturation forecast
        demand_component = clamp01(
            0.55 * demand_signal + 0.20 * clamp01(adr / 25000.0) + 0.25 * attr
        )
        supply_component = clamp01(
            0.50 * future_supply_pressure_score
            + 0.30 * clamp01(total_fac / 1200.0)
            + 0.20 * ward_sentiment
        )
        saturation_forecast_index = clamp01(
            0.5 + 0.9 * (supply_component - demand_component)
        )

        # C) Early regulatory risk proxy
        regulatory_tightening_probability = clamp01(
            0.30 * friction
            + 0.22 * high_risk_share
            + 0.18 * mean_risk
            + 0.15 * saturation_forecast_index
            + 0.10 * clamp01(demand_signal + 0.2)
            + 0.05 * ward_zoning
        )

        confidence = "medium"
        if municipal.get("mode") == "proxy_from_permits" or reins.get("mode") == "model_proxy":
            confidence = "low"
        elif construction.get("source_quality", {}).get("mlit_uncertainty") == "high":
            confidence = "low"

        wards_out[ward] = {
            "future_supply_pressure_score": round(future_supply_pressure_score, 4),
            "saturation_forecast_index": round(saturation_forecast_index, 4),
            "regulatory_tightening_probability": round(regulatory_tightening_probability, 4),
            "confidence": confidence,
            "inputs": {
                "pipeline_idx_city": round(pipeline_idx, 4),
                "demand_signal_city": round(demand_signal, 4),
                "ward_growth_ratio": round(growth_ratio, 4),
                "ward_friction": round(friction, 4),
                "ward_mean_risk": round(mean_risk, 4),
                "ward_high_risk_share": round(high_risk_share, 4),
                "municipal_entries_scaled": round(ward_muni, 4),
                "zoning_updates_scaled": round(ward_zoning, 4),
                "investor_sentiment_proxy": round(ward_sentiment, 4),
                "adr_estimate": round(adr, 2),
                "composite_score": round(comp_score, 4),
            },
        }

        if future_supply_pressure_score >= 0.65:
            hotspot_supply.append(ward)
        if saturation_forecast_index >= 0.65:
            hotspot_demand.append(ward)
        if regulatory_tightening_probability >= 0.60:
            hotspot_regulatory.append(ward)

    city = {
        "future_supply_pressure_score": round(
            sum(v["future_supply_pressure_score"] for v in wards_out.values()) / max(len(wards_out), 1),
            4,
        ),
        "saturation_forecast_index": round(
            sum(v["saturation_forecast_index"] for v in wards_out.values()) / max(len(wards_out), 1),
            4,
        ),
        "regulatory_tightening_probability": round(
            sum(v["regulatory_tightening_probability"] for v in wards_out.values()) / max(len(wards_out), 1),
            4,
        ),
    }

    return {
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "reference_periods": {
            "construction_pipeline_period": pipeline_period,
            "demand_signal_period": demand_period,
        },
        "city": city,
        "wards": wards_out,
        "map_layers": {
            "future_construction_hotspots": hotspot_supply,
            "demand_pressure_zones": hotspot_demand,
            "regulatory_friction_areas": hotspot_regulatory,
        },
    }


def main():
    print("=" * 70)
    print("BUILD PREDICTIVE INTELLIGENCE FEED (v1.0)")
    print("=" * 70)

    result = compute_metrics()
    out = {
        "version": "1.0",
        "methodology": {
            "future_supply_pressure_score": "combines construction starts index, municipal approvals/zoning, growth trajectory",
            "saturation_forecast_index": "demand signal versus projected supply pressure",
            "regulatory_tightening_probability": "heuristic from friction, risk concentration, occupancy pressure, and zoning activity",
            "warning": "Heuristic model; avoid overfitting and treat as early-warning intelligence.",
        },
        "uncertainty_and_lag": {
            "expected_reporting_lag_months": "1-3",
            "zoning_standardization_note": "Japanese zoning categories are normalized heuristically and should be reviewed.",
            "confidence_policy": "ward-level confidence lowered when municipal/reins are proxy-derived.",
        },
        **result,
    }

    with open(OUTPUT_PATH, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=2)

    print(f"  Output: {OUTPUT_PATH}")
    print(f"  City metrics: {out['city']}")
    print("=" * 70)


if __name__ == "__main__":
    main()
