"""
Generate investor-readable intelligence report from change detection data.

Transforms raw change deltas into natural-language insights, ward summaries,
alerts, and an executive summary. Produces both JSON and Markdown outputs.

Usage:
    python scripts/generate_report.py
    python scripts/generate_report.py --change-report path/to/report.json

Output:
    data/intelligence_report.json
    data/intelligence_report.md
"""

import argparse
import json
import os
import sys
from datetime import datetime

sys.stdout.reconfigure(encoding="utf-8", line_buffering=True)

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(BASE_DIR, "scripts"))

from pipeline_config import (
    DATA_DIR, CHANGE_REPORT_PATH, INTELLIGENCE_REPORT_JSON,
    INTELLIGENCE_REPORT_MD, WARDS, WARD_EN,
    LONGITUDINAL_REPORT_PATH,
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
def load_json(path):
    if not os.path.isfile(path):
        return None
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


# ---------------------------------------------------------------------------
# Permit insights
# ---------------------------------------------------------------------------
def interpret_permit_changes(permits, signals):
    """Generate natural-language insights from permit changes."""
    insights = []
    if not permits or permits.get("net_change", 0) == 0:
        return insights

    by_ward = permits.get("by_ward", {})
    for ward, changes in sorted(by_ward.items(),
                                 key=lambda x: abs(x[1].get("net", 0)),
                                 reverse=True):
        net = changes.get("net", 0)
        if net == 0:
            continue

        ward_en = WARD_EN.get(ward, ward)
        ward_signals = (signals or {}).get("wards", {}).get(ward, {})
        alert_level = ward_signals.get("alert_level", "unknown")
        total = ward_signals.get("saturation", {}).get("total", 0)

        if abs(net) > 10:
            severity = "high"
        elif abs(net) > 5:
            severity = "moderate"
        else:
            severity = "low"

        if net > 0:
            direction = "growth"
            # Build narrative
            by_type = permits.get("by_type", {})
            dominant = max(by_type, key=lambda t: by_type[t].get("added", 0),
                          default="")
            type_label = {
                "simple_lodging": "budget inn",
                "hotel_ryokan": "hotel/ryokan",
            }.get(dominant, dominant)

            if dominant == "simple_lodging" and net > 5:
                narrative = (
                    f"{net} new {type_label} permits in {ward_en} — "
                    f"saturation risk {'increasing' if alert_level == 'high' else 'moderate'} "
                    f"(alert: {alert_level}, total facilities: {total + net})"
                )
            elif dominant == "hotel_ryokan":
                narrative = (
                    f"{net} new {type_label} permit(s) in {ward_en} — "
                    f"full-service investment signal, "
                    f"{'despite high saturation' if alert_level == 'high' else 'consistent with growth trajectory'}"
                )
            else:
                narrative = (
                    f"{net} new permit(s) in {ward_en} "
                    f"(alert: {alert_level})"
                )
        else:
            direction = "contraction"
            narrative = (
                f"{abs(net)} permit(s) removed in {ward_en} — "
                f"possible closures or permit revocations"
            )

        insights.append({
            "ward": ward,
            "ward_en": ward_en,
            "severity": severity,
            "direction": direction,
            "headline": f"{'+' if net > 0 else ''}{net} permits in {ward_en}",
            "narrative": narrative,
        })

    return insights


# ---------------------------------------------------------------------------
# Permit velocity insights
# ---------------------------------------------------------------------------
def interpret_permit_velocity(permit_stats, signals):
    """Generate insights from permit velocity metrics."""
    insights = []
    velocity = (permit_stats or {}).get("permit_velocity")
    if not velocity:
        return insights

    city = velocity.get("city", {})
    by_ward = velocity.get("by_ward", {})

    # City-wide velocity summary
    rate = city.get("rate_per_month_12m", 0)
    momentum = city.get("momentum", "steady")
    yoy = city.get("yoy_change_pct")
    if rate > 0:
        yoy_str = f", {yoy:+.1f}% YoY" if yoy is not None else ""
        insights.append({
            "ward": None,
            "scope": "city",
            "headline": f"City-wide: {rate} permits/month ({momentum})",
            "narrative": (
                f"City-wide permit issuance at {rate} permits/month "
                f"(trailing 12 months{yoy_str}). Market momentum: {momentum}."
            ),
        })

    # Ward-level velocity highlights
    for ward in WARDS:
        v = by_ward.get(ward, {})
        ward_en = WARD_EN.get(ward, ward)
        ward_rate = v.get("rate_per_month_12m", 0)
        ward_momentum = v.get("momentum", "steady")
        ward_yoy = v.get("yoy_change_pct")
        ward_signals = (signals or {}).get("wards", {}).get(ward, {})
        alert_level = ward_signals.get("alert_level", "unknown")

        # Only report interesting cases
        if ward_momentum in ("accelerating", "decelerating") or (ward_rate > 3):
            yoy_str = f"{ward_yoy:+.1f}% YoY" if ward_yoy is not None else ""
            if ward_momentum == "accelerating" and alert_level == "high":
                context = " — accelerating into a saturated market"
            elif ward_momentum == "accelerating":
                context = " — growth signal"
            elif ward_momentum == "decelerating":
                context = " — cooling off"
            else:
                context = ""
            insights.append({
                "ward": ward,
                "scope": "ward",
                "headline": f"{ward_en}: {ward_rate}/month ({ward_momentum})",
                "narrative": (
                    f"{ward_en}: {ward_rate} permits/month, "
                    f"{yoy_str}{context}"
                ),
            })

    return insights


# ---------------------------------------------------------------------------
# Hotel market insights
# ---------------------------------------------------------------------------
def interpret_hotel_changes(hotels):
    """Generate insights from OSM hotel changes."""
    insights = []
    if not hotels:
        return insights

    for hotel in hotels.get("new_hotels", []):
        name = hotel.get("name") or hotel.get("name_en") or "Unnamed"
        htype = hotel.get("type", "hotel")
        insights.append({
            "type": "new_hotel",
            "headline": f"New {htype}: {name}",
            "narrative": (
                f"New {htype} '{name}' detected in OSM data — "
                f"operational presence confirmed"
            ),
        })

    for hotel in hotels.get("removed_hotels", []):
        name = hotel.get("name") or "Unnamed"
        insights.append({
            "type": "removed_hotel",
            "headline": f"Removed: {name}",
            "narrative": f"'{name}' no longer appears in OSM data — possible closure or data correction",
        })

    if hotels.get("modified_hotels"):
        count = len(hotels["modified_hotels"])
        insights.append({
            "type": "hotel_modifications",
            "headline": f"{count} hotel(s) modified",
            "narrative": f"{count} existing hotel(s) had data updates (name, type, or room count changes)",
        })

    return insights


# ---------------------------------------------------------------------------
# Ward trend summaries
# ---------------------------------------------------------------------------
def classify_trajectory(permit_net, signal_delta, risk_delta):
    """Classify ward trajectory from multiple signals (single-period fallback)."""
    score = 0
    if permit_net and permit_net > 5:
        score += 2
    elif permit_net and permit_net > 0:
        score += 1
    elif permit_net and permit_net < 0:
        score -= 1

    if signal_delta and signal_delta > 0.02:
        score += 1
    elif signal_delta and signal_delta < -0.02:
        score -= 1

    if score >= 2:
        return "accelerating"
    elif score >= 1:
        return "growing"
    elif score <= -1:
        return "decelerating"
    return "stable"


def classify_trajectory_with_trends(ward, permit_net, signal_delta, risk_delta,
                                     longitudinal):
    """Classify trajectory using longitudinal trend data when available."""
    if not longitudinal or longitudinal.get("status") != "complete":
        return classify_trajectory(permit_net, signal_delta, risk_delta), None

    ward_trends = longitudinal.get("ward_trends", {}).get(ward, {})
    if not ward_trends:
        return classify_trajectory(permit_net, signal_delta, risk_delta), None

    # Use multi-period trend signals
    fac_trend = ward_trends.get("total_facilities", {})
    comp_trend = ward_trends.get("composite_score", {})
    attr_trend = ward_trends.get("attractiveness_score", {})

    # Only use trends with sufficient data
    score = 0
    trend_signals = []

    if fac_trend.get("data_points", 0) >= 3:
        fac_dir = fac_trend.get("direction", "stable")
        fac_cons = fac_trend.get("consistency", 0)
        if fac_dir == "improving" and fac_cons >= 0.6:
            score += 2
            trend_signals.append("facilities growing consistently")
        elif fac_dir == "improving":
            score += 1
        elif fac_dir == "declining" and fac_cons >= 0.6:
            score -= 2
            trend_signals.append("facilities declining consistently")
        elif fac_dir == "declining":
            score -= 1

    if comp_trend.get("data_points", 0) >= 3:
        comp_dir = comp_trend.get("direction", "stable")
        if comp_dir == "improving":
            score += 1
        elif comp_dir == "declining":
            score -= 1

    # Also factor in single-period data
    if permit_net and permit_net > 5:
        score += 1
    elif permit_net and permit_net < -3:
        score -= 1

    if score >= 3:
        trajectory = "accelerating"
    elif score >= 1:
        trajectory = "growing"
    elif score <= -2:
        trajectory = "contracting"
    elif score <= -1:
        trajectory = "decelerating"
    else:
        trajectory = "stable"

    # Build trend context string
    periods = longitudinal.get("snapshots_analyzed", 0)
    trend_context = None
    if trend_signals:
        trend_context = f"{', '.join(trend_signals)} (over {periods} periods)"

    return trajectory, trend_context


def generate_ward_summaries(change_report, signals, revpar, permit_stats=None,
                            longitudinal=None):
    """Generate per-ward strategic summaries."""
    summaries = {}
    permits = change_report.get("permits", {})
    sig_changes = change_report.get("signals", {})
    velocity_data = (permit_stats or {}).get("permit_velocity", {}).get("by_ward", {})
    attract_changes = change_report.get("attractiveness", {})

    for ward in WARDS:
        ward_en = WARD_EN.get(ward, ward)

        # Permit net change
        permit_net = permits.get("by_ward", {}).get(ward, {}).get("net", 0)

        # Signal delta
        sig_ward = sig_changes.get("wards", {}).get(ward, {})
        score_delta = sig_ward.get("composite_score", {}).get("delta")

        # Risk delta
        risk_ward = change_report.get("risk", {}).get("ward_changes", {}).get(ward, {})
        risk_delta = risk_ward.get("mean_risk", {}).get("delta") if risk_ward else None

        # Attractiveness
        attract_ward = attract_changes.get("score_shifts", {}).get(ward, {})
        attract_delta = attract_ward.get("delta") if attract_ward else None

        # Current state from signals
        ward_signals = (signals or {}).get("wards", {}).get(ward, {})
        alert_level = ward_signals.get("alert_level", "unknown")
        total = ward_signals.get("saturation", {}).get("total", 0)

        # Current state from revpar
        ward_revpar = (revpar or {}).get("by_ward", {}).get(ward, {})
        attract_score = ward_revpar.get("attractiveness_score", 0)
        attract_label = ward_revpar.get("attractiveness_label", "")

        # Strategy label from demand model
        demand = load_json(os.path.join(DATA_DIR, "demand_model.json"))
        dm_ward = (demand or {}).get("by_ward", {}).get(ward, {})
        strategy = dm_ward.get("strategy", "")

        strategy_labels = {
            "saturated_hotspot": "Saturated Hotspot",
            "contested_growth": "Contested Growth",
            "growth_opportunity": "Growth Opportunity",
            "oversaturated": "Oversaturated",
            "balanced": "Balanced",
            "peripheral": "Peripheral",
        }
        strategy_label = strategy_labels.get(strategy, strategy.replace("_", " ").title())

        trajectory, trend_context = classify_trajectory_with_trends(
            ward, permit_net, score_delta, risk_delta, longitudinal
        )

        # Velocity context
        ward_vel = velocity_data.get(ward, {})
        ward_momentum = ward_vel.get("momentum")
        ward_rate = ward_vel.get("rate_per_month_12m", 0)

        # Build narrative
        parts = []
        if permit_net != 0:
            parts.append(f"{'+' if permit_net > 0 else ''}{permit_net} permits this period")
        if ward_momentum and ward_momentum != "dormant" and ward_rate > 0:
            parts.append(f"permit velocity {ward_rate}/month ({ward_momentum})")
        if score_delta:
            parts.append(f"composite score {'rose' if score_delta > 0 else 'fell'} by {abs(score_delta):.3f}")
        if attract_delta:
            parts.append(f"attractiveness {'improved' if attract_delta > 0 else 'declined'} by {abs(attract_delta):.1f} pts")

        if trend_context:
            parts.append(trend_context)

        narrative = f"{ward_en} ({ward}): {', '.join(parts)}." if parts else f"{ward_en}: no significant changes."

        # Recommendation
        if alert_level == "high" and permit_net > 5:
            recommendation = "Monitor closely — approaching saturation threshold"
        elif trajectory == "accelerating":
            recommendation = "Active growth — opportunity window may be narrowing"
        elif trajectory == "decelerating":
            recommendation = "Cooling market — watch for further contraction"
        elif attract_label == "High":
            recommendation = "Strong structural position — favourable entry conditions"
        elif attract_label == "Challenging":
            recommendation = "High barriers — consider alternative wards"
        else:
            recommendation = "Stable conditions — standard monitoring"

        summaries[ward] = {
            "ward_en": ward_en,
            "strategy": strategy_label,
            "trajectory": trajectory,
            "alert_level": alert_level,
            "total_facilities": total,
            "attractiveness_score": attract_score,
            "attractiveness_label": attract_label,
            "permit_velocity": ward_rate,
            "permit_momentum": ward_momentum or "unknown",
            "narrative": narrative,
            "recommendation": recommendation,
        }

    return summaries


# ---------------------------------------------------------------------------
# Alert system
# ---------------------------------------------------------------------------
def generate_alerts(change_report, signals):
    """Generate alerts from change data."""
    alerts = []

    # Alert: saturation breach (>20 new facilities in a ward)
    permits = change_report.get("permits", {})
    for ward, changes in permits.get("by_ward", {}).items():
        if changes.get("net", 0) > 20:
            alerts.append({
                "severity": "high",
                "type": "saturation_breach",
                "ward": ward,
                "ward_en": WARD_EN.get(ward, ""),
                "message": (
                    f"{WARD_EN.get(ward, ward)} added {changes['net']} facilities — "
                    f"rapid saturation"
                ),
            })

    # Alert: alert level escalation
    for ac in change_report.get("signals", {}).get("alert_level_changes", []):
        # Only alert on escalation (low->moderate, moderate->high)
        levels = {"low": 0, "moderate": 1, "high": 2}
        if levels.get(ac.get("after"), 0) > levels.get(ac.get("before"), 0):
            alerts.append({
                "severity": "high",
                "type": "alert_level_escalation",
                "ward": ac["ward"],
                "ward_en": ac["ward_en"],
                "message": (
                    f"{ac['ward_en']} alert level escalated: "
                    f"{ac['before']} -> {ac['after']}"
                ),
            })

    # Alert: new hotel cluster (3+ new hotels)
    hotels = change_report.get("hotels_osm", {})
    new_count = len(hotels.get("new_hotels", []))
    if new_count >= 3:
        alerts.append({
            "severity": "moderate",
            "type": "new_hotel_cluster",
            "message": f"{new_count} new hotels detected in OSM — cluster emergence signal",
        })

    # Alert: attractiveness shift (>5 points)
    for ward, shift in change_report.get("attractiveness", {}).get("score_shifts", {}).items():
        d = shift.get("delta", 0)
        if abs(d) > 5:
            direction = "improved" if d > 0 else "declined"
            alerts.append({
                "severity": "moderate",
                "type": "attractiveness_shift",
                "ward": ward,
                "ward_en": WARD_EN.get(ward, ""),
                "message": (
                    f"{WARD_EN.get(ward, ward)} attractiveness {direction} by "
                    f"{abs(d):.1f} points ({shift.get('before', 0):.1f} -> {shift.get('after', 0):.1f})"
                ),
            })

    # Sort: high severity first
    alerts.sort(key=lambda a: {"high": 0, "moderate": 1, "low": 2}.get(a["severity"], 3))
    return alerts


# ---------------------------------------------------------------------------
# Executive summary
# ---------------------------------------------------------------------------
def generate_executive_summary(change_report, alerts, ward_summaries):
    """Generate top-line summary paragraph."""
    if change_report.get("is_baseline"):
        return "Baseline report — first pipeline run. No prior data available for comparison. All current values established as reference points for future monitoring."

    parts = []

    # Permits
    permit_net = change_report.get("permits", {}).get("net_change", 0)
    if permit_net != 0:
        parts.append(f"{abs(permit_net)} net {'new' if permit_net > 0 else 'fewer'} accommodation permits city-wide")

    # Hotels
    hotel_net = change_report.get("hotels_osm", {}).get("net_change", 0)
    if hotel_net != 0:
        parts.append(f"{abs(hotel_net)} {'new' if hotel_net > 0 else 'fewer'} hotel(s) in OSM data")

    # Alert count
    high_alerts = [a for a in alerts if a["severity"] == "high"]
    if high_alerts:
        parts.append(f"{len(high_alerts)} high-severity alert(s)")

    # Significance
    significance = change_report.get("summary", {}).get("significance", "none")
    if significance == "none":
        return "No significant changes detected this period. Market conditions remain stable across all wards."

    # Top ward change
    accelerating = [w for w, s in ward_summaries.items() if s["trajectory"] == "accelerating"]
    if accelerating:
        names = [ward_summaries[w]["ward_en"] for w in accelerating[:3]]
        parts.append(f"accelerating growth in {', '.join(names)}")

    return ". ".join(parts) + "." if parts else "Minor changes detected; no significant market shifts."


# ---------------------------------------------------------------------------
# Markdown report
# ---------------------------------------------------------------------------
def render_markdown(report):
    """Render intelligence report as Markdown."""
    lines = []
    lines.append("# Kyoto Accommodation Intelligence Report")

    period = report.get("period", {})
    if period.get("from") and period.get("to"):
        lines.append(f"**Period:** {period['from']} — {period['to']}")
    lines.append(f"**Generated:** {report.get('generated_at', '')[:10]}")
    lines.append("")

    # Executive summary
    lines.append("## Executive Summary")
    lines.append(report.get("executive_summary", ""))
    lines.append("")

    # Alerts
    alerts = report.get("alerts", [])
    if alerts:
        lines.append("## Alerts")
        for a in alerts:
            sev = a["severity"].upper()
            lines.append(f"- **{sev}** {a['message']}")
        lines.append("")

    # Permit intelligence
    permit_insights = report.get("permit_intelligence", [])
    if permit_insights:
        lines.append("## Permit Changes")
        for ins in permit_insights:
            lines.append(f"- **{ins['headline']}** — {ins['narrative']}")
        lines.append("")

    # Permit velocity
    velocity_insights = report.get("permit_velocity_intelligence", [])
    if velocity_insights:
        lines.append("## Permit Pipeline")
        for ins in velocity_insights:
            lines.append(f"- {ins['narrative']}")
        lines.append("")

    # Hotel market
    hotel_insights = report.get("hotel_market_intelligence", [])
    if hotel_insights:
        lines.append("## Hotel Market")
        for ins in hotel_insights:
            lines.append(f"- {ins['narrative']}")
        lines.append("")

    # Ward analysis
    ward_summaries = report.get("ward_summaries", {})
    if ward_summaries:
        lines.append("## Ward Analysis")
        # Sort by attractiveness score descending
        sorted_wards = sorted(
            ward_summaries.items(),
            key=lambda x: x[1].get("attractiveness_score", 0),
            reverse=True,
        )
        for ward, summary in sorted_wards:
            ward_en = summary.get("ward_en", "")
            strategy = summary.get("strategy", "")
            trajectory = summary.get("trajectory", "stable")
            lines.append(f"### {ward_en} ({ward}) — {strategy}")
            lines.append(f"- Trajectory: {trajectory.title()}")
            lines.append(f"- Alert level: {summary.get('alert_level', 'unknown')}")
            lines.append(f"- Total facilities: {summary.get('total_facilities', 0)}")
            lines.append(f"- Attractiveness: {summary.get('attractiveness_score', 0):.1f} ({summary.get('attractiveness_label', '')})")
            vel = summary.get("permit_velocity", 0)
            mom = summary.get("permit_momentum", "unknown")
            if vel > 0 and mom != "dormant":
                lines.append(f"- Permit velocity: {vel}/month ({mom})")
            lines.append(f"- {summary.get('narrative', '')}")
            lines.append(f"- **Recommendation:** {summary.get('recommendation', '')}")
            lines.append("")

    # Data quality
    dq = report.get("data_quality", {})
    if dq:
        lines.append("## Data Quality")
        lines.append(f"- Pipeline status: {dq.get('pipeline_status', 'unknown')}")
        lines.append(f"- Comparison period: {report.get('period', {}).get('days', '?')} days")
        lines.append("")

    lines.append("---")
    lines.append("*Generated by Kyoto Decoded automated monitoring pipeline*")

    return "\n".join(lines)


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------
def main():
    parser = argparse.ArgumentParser(
        description="Kyoto Decoded intelligence report generator"
    )
    parser.add_argument("--change-report",
                        default=CHANGE_REPORT_PATH,
                        help="Path to change_report.json")
    args = parser.parse_args()

    print("=" * 70)
    print("KYOTO DECODED — INTELLIGENCE REPORT")
    print("=" * 70)

    # Load change report
    change_report = load_json(args.change_report)
    if not change_report:
        print(f"  ERROR: Change report not found at {args.change_report}")
        print("  Run detect_changes.py first.")
        print("=" * 70)
        return

    # Load current data for context
    signals = load_json(os.path.join(DATA_DIR, "strategic_signals.json"))
    revpar = load_json(os.path.join(DATA_DIR, "revpar_model.json"))
    permit_stats = load_json(os.path.join(DATA_DIR, "hotel_permit_stats.json"))
    longitudinal = load_json(LONGITUDINAL_REPORT_PATH)

    is_baseline = change_report.get("is_baseline", False)

    # Permit velocity insights (available in both modes)
    print("  Generating permit velocity insights...")
    velocity_insights = interpret_permit_velocity(permit_stats, signals)
    print(f"    {len(velocity_insights)} insight(s)")

    if is_baseline:
        print("  Mode: BASELINE (first run)")
        permit_insights = []
        hotel_insights = []
        # Generate ward summaries even in baseline mode (uses current data + velocity)
        ward_summaries = generate_ward_summaries(
            change_report, signals, revpar, permit_stats, longitudinal
        )
        alerts = []
    else:
        print("  Mode: COMPARISON")

        # Generate insights
        print("  Generating permit insights...")
        permit_insights = interpret_permit_changes(
            change_report.get("permits"), signals
        )
        print(f"    {len(permit_insights)} insight(s)")

        print("  Generating hotel market insights...")
        hotel_insights = interpret_hotel_changes(
            change_report.get("hotels_osm")
        )
        print(f"    {len(hotel_insights)} insight(s)")

        print("  Generating ward summaries...")
        ward_summaries = generate_ward_summaries(
            change_report, signals, revpar, permit_stats, longitudinal
        )
        print(f"    {len(ward_summaries)} ward(s)")

        print("  Checking alert rules...")
        alerts = generate_alerts(change_report, signals)
        print(f"    {len(alerts)} alert(s)")

    # Executive summary
    executive_summary = generate_executive_summary(
        change_report, alerts, ward_summaries
    )

    # Period info
    comparison = change_report.get("comparison", {})
    period = {
        "from": (comparison.get("before_snapshot") or "")[:10].replace("T", " "),
        "to": (comparison.get("after_snapshot") or "")[:10].replace("T", " "),
        "days": comparison.get("days_between"),
    }

    # Build report
    report = {
        "report_id": change_report.get("report_id", ""),
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "is_baseline": is_baseline,
        "period": period,
        "executive_summary": executive_summary,
        "alerts": alerts,
        "permit_intelligence": permit_insights,
        "permit_velocity_intelligence": velocity_insights,
        "hotel_market_intelligence": hotel_insights,
        "ward_summaries": ward_summaries,
        "data_quality": {
            "pipeline_status": "completed",
            "comparison_days": comparison.get("days_between"),
            "significance": change_report.get("summary", {}).get("significance", "unknown"),
        },
    }

    # Write JSON
    with open(INTELLIGENCE_REPORT_JSON, "w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=2)
    print(f"\n  JSON report: {INTELLIGENCE_REPORT_JSON}")

    # Write Markdown
    md = render_markdown(report)
    with open(INTELLIGENCE_REPORT_MD, "w", encoding="utf-8") as f:
        f.write(md)
    print(f"  Markdown report: {INTELLIGENCE_REPORT_MD}")

    # Print summary
    print(f"\n  Executive summary:")
    print(f"    {executive_summary}")
    if alerts:
        print(f"\n  Alerts:")
        for a in alerts:
            print(f"    [{a['severity'].upper()}] {a['message']}")

    print("=" * 70)


if __name__ == "__main__":
    main()
