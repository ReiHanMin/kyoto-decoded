/* ===== Game Configuration =====
   Property types, event templates, cost tables, and balance tuning.
   All monetary values in JPY. */

const CONFIG = {

  // Starting state
  STARTING_CASH: 50_000_000,  // ¥50M
  MAX_LOAN_RATIO: 2.0,        // Can borrow up to 2x current cash
  LOAN_QUARTERLY_RATE: 0.01,  // ~4% annual
  WIN_NET_WORTH: 500_000_000, // ¥500M to win

  // Ward name mappings
  WARDS: [
    "上京区", "下京区", "中京区", "伏見区", "北区",
    "南区", "右京区", "山科区", "左京区", "東山区", "西京区",
  ],

  WARD_EN: {
    "上京区": "Kamigyo",  "下京区": "Shimogyo", "中京区": "Nakagyo",
    "伏見区": "Fushimi",  "北区": "Kita",       "南区": "Minami",
    "右京区": "Ukyo",     "山科区": "Yamashina", "左京区": "Sakyo",
    "東山区": "Higashiyama", "西京区": "Nishikyo",
  },

  QUARTER_MONTHS: {
    1: [1, 2, 3],
    2: [4, 5, 6],
    3: [7, 8, 9],
    4: [10, 11, 12],
  },

  QUARTER_LABELS: { 1: "Q1", 2: "Q2", 3: "Q3", 4: "Q4" },

  // Property types available for purchase
  PROPERTY_TYPES: [
    {
      id: "hostel",
      name: "Budget Hostel",
      cost: 15_000_000,
      units: 20,
      adrMult: 0.35,
      occMult: 1.15,
      opexPerUnit: 30_000,
      description: "Backpacker-friendly dormitory beds. High occupancy, low rates.",
    },
    {
      id: "business",
      name: "Business Hotel",
      cost: 80_000_000,
      units: 40,
      adrMult: 0.85,
      occMult: 1.05,
      opexPerUnit: 60_000,
      description: "Standard rooms for business travelers. Solid all-round performer.",
    },
    {
      id: "ryokan",
      name: "Boutique Ryokan",
      cost: 120_000_000,
      units: 12,
      adrMult: 1.80,
      occMult: 0.90,
      opexPerUnit: 120_000,
      description: "Traditional Japanese inn. Premium rates, seasonal demand.",
    },
    {
      id: "luxury",
      name: "Luxury Hotel",
      cost: 300_000_000,
      units: 60,
      adrMult: 2.20,
      occMult: 0.80,
      opexPerUnit: 150_000,
      description: "High-end accommodation. Highest rates but needs reputation.",
    },
    {
      id: "minpaku",
      name: "Minpaku (Airbnb)",
      cost: 8_000_000,
      units: 3,
      adrMult: 0.70,
      occMult: 0.95,
      opexPerUnit: 20_000,
      description: "Short-term rental units. Low cost entry, regulatory risk.",
    },
  ],

  // Renovation tiers
  RENOVATION: {
    cost: 10_000_000,      // Base ¥10M
    adrBoost: 0.15,        // +15% ADR multiplier
    duration: 1,           // 1 quarter downtime
  },

  // Conversion cost = 30% of target type cost, 2 quarter downtime
  CONVERSION_COST_RATIO: 0.30,
  CONVERSION_DURATION: 2,

  // Events — weighted pool, some season-locked
  EVENTS: [
    {
      id: "cherry_blossom",
      name: "Cherry Blossom Boom",
      description: "Sakura season brings a wave of tourists to Kyoto.",
      quarter: 2,       // Q2 only (Apr-Jun)
      weight: 40,
      impact: { type: "occupancy_mult", value: 1.30, duration: 1, scope: "all" },
      sentiment: "positive",
    },
    {
      id: "autumn_foliage",
      name: "Autumn Foliage Rush",
      description: "Koyo season — temples packed with leaf-peepers.",
      quarter: 4,       // Q4 only (Oct-Dec)
      weight: 35,
      impact: { type: "occupancy_mult", value: 1.25, duration: 1, scope: "all" },
      sentiment: "positive",
    },
    {
      id: "typhoon",
      name: "Typhoon Season",
      description: "Major typhoon disrupts travel plans across Kansai.",
      quarter: 3,       // Q3 only (Jul-Sep)
      weight: 25,
      impact: { type: "occupancy_mult", value: 0.80, duration: 1, scope: "all" },
      sentiment: "negative",
    },
    {
      id: "tourism_boom",
      name: "International Tourism Boom",
      description: "Weak yen and new routes drive record international arrivals.",
      quarter: null,     // Any quarter
      weight: 12,
      impact: { type: "adr_mult", value: 1.10, duration: 2, scope: "all" },
      sentiment: "positive",
    },
    {
      id: "earthquake_scare",
      name: "Earthquake Scare",
      description: "Seismic activity triggers cancellations across the region.",
      quarter: null,
      weight: 8,
      impact: { type: "occupancy_mult", value: 0.85, duration: 1, scope: "all" },
      sentiment: "negative",
    },
    {
      id: "new_regulation",
      name: "New Minpaku Regulation",
      description: "City tightens rules on short-term rentals in high-alert wards.",
      quarter: null,
      weight: 15,
      impact: { type: "minpaku_occ_penalty", value: -0.10, duration: -1, scope: "high_alert" },
      sentiment: "negative",
    },
    {
      id: "tax_hike",
      name: "Accommodation Tax Increase",
      description: "Kyoto raises accommodation tax, mirroring the 2026 revision.",
      quarter: null,
      weight: 8,
      impact: { type: "tax_increase", value: 1.5, duration: -1, scope: "all" },
      sentiment: "negative",
      oneTime: true,
    },
    {
      id: "competitor_entry",
      name: "Major Chain Expansion",
      description: "A large hotel chain opens properties in an undersupplied ward.",
      quarter: null,
      weight: 10,
      impact: { type: "supply_increase", value: 0.05, duration: -1, scope: "low_friction" },
      sentiment: "negative",
    },
    {
      id: "shinkansen_station",
      name: "New Transit Development",
      description: "New transit connection boosts accessibility to a growing ward.",
      quarter: null,
      weight: 6,
      impact: { type: "attractiveness_boost", value: 15, duration: -1, scope: "high_growth" },
      sentiment: "positive",
      oneTime: true,
    },
    {
      id: "festival",
      name: "Gion Matsuri Festival",
      description: "Japan's most famous festival draws massive crowds to central Kyoto.",
      quarter: 3,       // Q3 (July)
      weight: 30,
      impact: { type: "occupancy_mult", value: 1.15, duration: 1, scope: "central" },
      sentiment: "positive",
    },
  ],

  // ADR annual growth (applied quarterly as /4)
  ADR_ANNUAL_GROWTH: 0.04,   // 4% per year

  // Market dynamics
  LAND_PRICE_QUARTERLY_DRIFT: 0.01,  // ±1% per quarter random
  SUPPLY_OCCUPANCY_PRESSURE: 0.02,   // 2% occ drop per 10% supply increase

  // Sale price: base property value × (0.85 to 1.15) based on ward attractiveness
  SALE_PRICE_RANGE: 0.15,

  // Balance tuning (risk + solvency pressure)
  BASE_FIXED_OPEX_RATE_Q: 0.004,      // 0.4% of purchase cost per quarter
  RISK_OCC_PENALTY_PER_POINT: 0.006,  // Above threshold: occupancy penalty per risk point
  RISK_OPEX_PER_POINT: 0.008,         // Above threshold: opex increase per risk point
  RISK_THRESHOLD: 50,                 // Risk score where penalties start
  HIGH_DEBT_RATIO: 0.75,              // Debt/assets threshold for stress penalty
  HIGH_DEBT_PENALTY_Q: 0.005,         // Extra quarterly debt penalty when over threshold
};
