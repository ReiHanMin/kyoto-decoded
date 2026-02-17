"""
Build transaction market proxy feed (REINS-style) for Kyoto.

Preferred input (if user has access and exports data):
  - data/reins_transactions.csv
  Columns expected (flexible): period, property_type, transaction_count,
                               avg_price_jpy, ward

Fallback:
  - derive sentiment proxy from existing local model outputs
    (revpar_model.json + strategic_signals.json) with explicit low confidence.

Output:
  data/reins_market_proxy.json
"""

import csv
import json
import os
import statistics
import sys
from datetime import datetime

sys.stdout.reconfigure(encoding="utf-8", line_buffering=True)

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA_DIR = os.path.join(BASE_DIR, "data")
OUTPUT_PATH = os.path.join(DATA_DIR, "reins_market_proxy.json")
CSV_PATH = os.path.join(DATA_DIR, "reins_transactions.csv")
REVPAR_PATH = os.path.join(DATA_DIR, "revpar_model.json")
SIGNALS_PATH = os.path.join(DATA_DIR, "strategic_signals.json")


def load_json(path):
    if not os.path.isfile(path):
        return None
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except (OSError, json.JSONDecodeError):
        return None


def parse_period(s):
    txt = str(s or "").strip()
    if len(txt) >= 7:
        return txt[:7]
    return None


def safe_float(v):
    try:
        return float(str(v).replace(",", ""))
    except (TypeError, ValueError):
        return None


def load_reins_csv():
    if not os.path.isfile(CSV_PATH):
        return []
    out = []
    with open(CSV_PATH, "r", encoding="utf-8-sig") as f:
        rd = csv.DictReader(f)
        for r in rd:
            period = parse_period(r.get("period") or r.get("month"))
            t_count = safe_float(r.get("transaction_count") or r.get("count"))
            price = safe_float(r.get("avg_price_jpy") or r.get("price"))
            p_type = r.get("property_type") or "unknown"
            ward = r.get("ward")
            if period and t_count is not None:
                out.append(
                    {
                        "period": period,
                        "property_type": p_type,
                        "transaction_count": int(t_count),
                        "avg_price_jpy": price,
                        "ward": ward,
                        "confidence": "high",
                    }
                )
    return out


def proxy_from_models():
    revpar = load_json(REVPAR_PATH) or {}
    signals = load_json(SIGNALS_PATH) or {}
    by_ward = []
    rw = revpar.get("by_ward", {})
    sw = signals.get("wards", {})

    for ward, rv in rw.items():
        growth = sw.get(ward, {}).get("growth", {}).get("ratio", 0.0)
        friction = sw.get(ward, {}).get("friction", {}).get("all_pct", 0.0)
        attractiveness = rv.get("attractiveness_score", 50.0)
        land = rv.get("land_price_m2", 0.0)

        sentiment = max(0.0, min(1.0, 0.45 * (attractiveness / 100) + 0.35 * min(growth / 1.5, 1.0) + 0.20 * (1 - friction / 100)))
        by_ward.append(
            {
                "ward": ward,
                "transaction_count_proxy": int(20 + sentiment * 180),
                "price_trend_proxy": round((land / max(land, 1)) * 0.0 + (sentiment - 0.5), 4),
                "investor_sentiment": round(sentiment, 4),
                "confidence": "low",
            }
        )
    return by_ward


def aggregate_period(rows):
    by_period = {}
    for r in rows:
        p = r["period"]
        if p not in by_period:
            by_period[p] = {"period": p, "transaction_count": 0, "prices": []}
        by_period[p]["transaction_count"] += int(r["transaction_count"])
        if r.get("avg_price_jpy") is not None:
            by_period[p]["prices"].append(float(r["avg_price_jpy"]))

    out = []
    for p in sorted(by_period):
        row = by_period[p]
        avg_price = round(statistics.mean(row["prices"]), 2) if row["prices"] else None
        out.append(
            {
                "period": p,
                "transaction_count": row["transaction_count"],
                "avg_price_jpy": avg_price,
            }
        )
    return out


def main():
    print("=" * 70)
    print("FETCH REINS MARKET PROXY (v1.0)")
    print("=" * 70)

    rows = load_reins_csv()
    mode = "csv"

    if rows:
        period_series = aggregate_period(rows)
        by_ward_proxy = []
        confidence = "high"
    else:
        mode = "model_proxy"
        by_ward_proxy = proxy_from_models()
        period_series = []
        confidence = "low"

    output = {
        "version": "1.0",
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "mode": mode,
        "confidence": confidence,
        "purpose": [
            "Detect investor sentiment shifts",
            "Detect pre-construction speculation",
            "Observe market response to pipeline growth",
        ],
        "period_series": period_series,
        "by_ward_proxy": by_ward_proxy,
        "notes": [
            "This feed is not permit data.",
            "If REINS direct data is unavailable, proxy mode is heuristic and low-confidence.",
        ],
    }

    with open(OUTPUT_PATH, "w", encoding="utf-8") as f:
        json.dump(output, f, ensure_ascii=False, indent=2)

    print(f"  Mode:    {mode}")
    print(f"  Output:  {OUTPUT_PATH}")
    print("=" * 70)


if __name__ == "__main__":
    main()
