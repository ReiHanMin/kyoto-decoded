/* ===== Data Layer =====
   Loads pipeline JSON files and normalizes into a single WARD_DATA object.
   Falls back to hardcoded data if JSON files are unavailable. */

const GameData = (() => {

  // Ward data populated after loading
  let WARD_DATA = {};
  let SEASONALITY = {};
  let MONTHLY_OCCUPANCY = {};
  let loaded = false;

  // Hardcoded fallback (from pipeline outputs, snapshot Feb 2026)
  const FALLBACK = {
    "上京区": { nameEn: "Kamigyo", adr: 15616, occupancy: 66.2, revpar: 15036, landPrice: 614000, attractiveness: 49.1, taxCurrent: 200, tax2026: 400, riskScore: 63.5, topRiskFactor: "competition", totalFacilities: 372, frictionPct: 26.3, growthRatio: 0.46, compositeScore: 0.606, alertLevel: "moderate", tourismPull: 0.499 },
    "下京区": { nameEn: "Shimogyo", adr: 18400, occupancy: 73.8, revpar: 18200, landPrice: 2454928, attractiveness: 58.3, taxCurrent: 200, tax2026: 400, riskScore: 60.3, topRiskFactor: "competition", totalFacilities: 1097, frictionPct: 9.3, growthRatio: 0.72, compositeScore: 0.733, alertLevel: "high", tourismPull: 0.566 },
    "中京区": { nameEn: "Nakagyo", adr: 16800, occupancy: 70.5, revpar: 16500, landPrice: 1977214, attractiveness: 62.8, taxCurrent: 200, tax2026: 400, riskScore: 53.7, topRiskFactor: "competition", totalFacilities: 700, frictionPct: 9.0, growthRatio: 0.69, compositeScore: 0.508, alertLevel: "moderate", tourismPull: 0.496 },
    "伏見区": { nameEn: "Fushimi", adr: 12500, occupancy: 60.1, revpar: 10800, landPrice: 196217, attractiveness: 71.2, taxCurrent: 200, tax2026: 400, riskScore: 52.7, topRiskFactor: "type_vulnerability", totalFacilities: 260, frictionPct: 22.3, growthRatio: 0.58, compositeScore: 0.452, alertLevel: "moderate", tourismPull: 0.297 },
    "北区":   { nameEn: "Kita", adr: 13200, occupancy: 58.4, revpar: 10200, landPrice: 273491, attractiveness: 51.3, taxCurrent: 200, tax2026: 400, riskScore: 59.1, topRiskFactor: "type_vulnerability", totalFacilities: 169, frictionPct: 24.3, growthRatio: 0.63, compositeScore: 0.517, alertLevel: "moderate", tourismPull: 0.334 },
    "南区":   { nameEn: "Minami", adr: 14100, occupancy: 65.3, revpar: 13500, landPrice: 758800, attractiveness: 45.8, taxCurrent: 200, tax2026: 400, riskScore: 67.7, topRiskFactor: "friction", totalFacilities: 474, frictionPct: 11.0, growthRatio: 1.19, compositeScore: 0.707, alertLevel: "high", tourismPull: 0.629 },
    "右京区": { nameEn: "Ukyo", adr: 13800, occupancy: 61.2, revpar: 11400, landPrice: 247588, attractiveness: 54.6, taxCurrent: 200, tax2026: 400, riskScore: 56.4, topRiskFactor: "type_vulnerability", totalFacilities: 206, frictionPct: 19.4, growthRatio: 0.33, compositeScore: 0.396, alertLevel: "low", tourismPull: 0.382 },
    "山科区": { nameEn: "Yamashina", adr: 7000, occupancy: 55.8, revpar: 5600, landPrice: 160346, attractiveness: 58.0, taxCurrent: 200, tax2026: 200, riskScore: 54.2, topRiskFactor: "type_vulnerability", totalFacilities: 80, frictionPct: 28.8, growthRatio: 0.29, compositeScore: 0.324, alertLevel: "low", tourismPull: 0.259 },
    "左京区": { nameEn: "Sakyo", adr: 14200, occupancy: 63.5, revpar: 12800, landPrice: 283945, attractiveness: 56.4, taxCurrent: 200, tax2026: 400, riskScore: 55.8, topRiskFactor: "competition", totalFacilities: 245, frictionPct: 20.8, growthRatio: 0.53, compositeScore: 0.478, alertLevel: "moderate", tourismPull: 0.455 },
    "東山区": { nameEn: "Higashiyama", adr: 19376, occupancy: 72.1, revpar: 17800, landPrice: 1245000, attractiveness: 42.5, taxCurrent: 200, tax2026: 400, riskScore: 66.8, topRiskFactor: "competition", totalFacilities: 342, frictionPct: 15.5, growthRatio: 0.82, compositeScore: 0.885, alertLevel: "high", tourismPull: 0.760 },
    "西京区": { nameEn: "Nishikyo", adr: 11500, occupancy: 56.2, revpar: 8900, landPrice: 251292, attractiveness: 68.2, taxCurrent: 200, tax2026: 400, riskScore: 50.1, topRiskFactor: "type_vulnerability", totalFacilities: 65, frictionPct: 30.8, growthRatio: 0.22, compositeScore: 0.282, alertLevel: "low", tourismPull: 0.305 },
  };

  const FALLBACK_SEASONALITY = {
    1: 0.85, 2: 0.72, 3: 0.98, 4: 1.42, 5: 1.28, 6: 0.78,
    7: 0.92, 8: 1.15, 9: 0.88, 10: 1.30, 11: 1.38, 12: 0.85,
  };

  const FALLBACK_MONTHLY_OCC = {
    1: 58.2, 2: 52.4, 3: 68.5, 4: 82.3, 5: 76.8, 6: 55.1,
    7: 63.4, 8: 71.2, 9: 60.7, 10: 78.9, 11: 83.6, 12: 62.5,
  };

  async function loadJSON(path) {
    try {
      const resp = await fetch(path);
      if (!resp.ok) return null;
      return await resp.json();
    } catch {
      return null;
    }
  }

  async function load() {
    // Try to load pipeline JSONs from ../data/
    const [revpar, risk, signals, interaction, scenarios, demand] = await Promise.all([
      loadJSON("../data/revpar_model.json"),
      loadJSON("../data/risk_scores.json"),
      loadJSON("../data/strategic_signals.json"),
      loadJSON("../data/spatial_interaction.json"),
      loadJSON("../data/scenario_projections.json"),
      loadJSON("../data/demand_model.json"),
    ]);

    // Seasonality & monthly occupancy
    if (demand && demand.seasonality) {
      for (const [m, v] of Object.entries(demand.seasonality)) {
        SEASONALITY[parseInt(m)] = v;
      }
    } else {
      Object.assign(SEASONALITY, FALLBACK_SEASONALITY);
    }

    if (demand && demand.monthly_occupancy) {
      for (const [m, v] of Object.entries(demand.monthly_occupancy)) {
        MONTHLY_OCCUPANCY[parseInt(m)] = v;
      }
    } else {
      Object.assign(MONTHLY_OCCUPANCY, FALLBACK_MONTHLY_OCC);
    }

    // Build per-ward data
    for (const ward of CONFIG.WARDS) {
      const fb = FALLBACK[ward] || {};

      const rw = revpar?.by_ward?.[ward] || {};
      const rk = risk?.by_ward?.[ward] || {};
      const sw = signals?.wards?.[ward] || {};
      const iw = interaction?.by_ward?.[ward] || {};
      const sp = scenarios?.scenarios?.baseline?.wards?.[ward] || {};

      WARD_DATA[ward] = {
        nameEn:          rw.name_en || fb.nameEn || CONFIG.WARD_EN[ward],
        adr:             rw.adr_estimate || fb.adr,
        occupancy:       rw.occupancy_annual_est || fb.occupancy,
        revpar:          rw.revpar_latest || fb.revpar,
        landPrice:       rw.land_price_m2 || fb.landPrice,
        attractiveness:  rw.attractiveness_score ?? fb.attractiveness,
        taxCurrent:      rw.tax_current ?? fb.taxCurrent,
        tax2026:         rw.tax_2026 ?? fb.tax2026,
        riskScore:       rk.mean_risk ?? fb.riskScore,
        topRiskFactor:   rk.top_factor || fb.topRiskFactor,
        totalFacilities: sw.saturation?.total ?? fb.totalFacilities,
        frictionPct:     sw.friction?.all_pct ?? fb.frictionPct,
        growthRatio:     sw.growth?.ratio ?? fb.growthRatio,
        compositeScore:  sw.composite_score ?? fb.compositeScore,
        alertLevel:      sw.alert_level || fb.alertLevel,
        tourismPull:     iw.mean_pull ?? fb.tourismPull,
        supplyYearly:    sp.yearly?.[0]?.new_total || 0,
      };
    }

    loaded = true;
    console.log("[GameData] Loaded ward data for", Object.keys(WARD_DATA).length, "wards");
    return true;
  }

  function getWard(ward) { return WARD_DATA[ward]; }
  function getAllWards() { return WARD_DATA; }
  function getSeasonality(month) { return SEASONALITY[month] || 1.0; }
  function getMonthlyOccupancy(month) { return MONTHLY_OCCUPANCY[month] || 65.0; }
  function isLoaded() { return loaded; }

  return { load, getWard, getAllWards, getSeasonality, getMonthlyOccupancy, isLoaded };
})();
