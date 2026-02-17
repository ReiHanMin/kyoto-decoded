/* eslint-disable no-console */
const fs = require("fs");
const path = require("path");
const vm = require("vm");

function loadIntoContext(ctx, relPath, globalName) {
  const fullPath = path.join(__dirname, "..", relPath);
  const src = fs.readFileSync(fullPath, "utf8");
  const wrapped = `${src}\n;globalThis.${globalName}=${globalName};`;
  vm.runInContext(wrapped, ctx, { filename: relPath });
}

function makeRng(seed) {
  let s = seed >>> 0;
  return () => {
    s = (1664525 * s + 1013904223) >>> 0;
    return s / 4294967296;
  };
}

function assert(condition, message) {
  if (!condition) throw new Error(message);
}

function makeContext(seed = 12345) {
  const rng = makeRng(seed);
  const math = Object.create(Math);
  math.random = rng;

  const localStore = new Map();
  const ctx = vm.createContext({
    console,
    Math: math,
    localStorage: {
      getItem: key => localStore.has(key) ? localStore.get(key) : null,
      setItem: (key, val) => localStore.set(key, String(val)),
      removeItem: key => localStore.delete(key),
    },
  });

  loadIntoContext(ctx, "game/js/config.js", "CONFIG");

  const wards = ctx.CONFIG.WARDS;
  const equalWard = {
    adr: 15000,
    occupancy: 65,
    landPrice: 500000,
    attractiveness: 55,
    taxCurrent: 200,
    tax2026: 400,
    riskScore: 55,
    topRiskFactor: "competition",
    totalFacilities: 200,
    frictionPct: 15,
    growthRatio: 0.5,
    alertLevel: "moderate",
    tourismPull: 0.5,
    supplyYearly: 16,
  };

  const wardMap = {};
  for (const w of wards) wardMap[w] = { ...equalWard };

  ctx.GameData = {
    getWard: ward => wardMap[ward],
    getAllWards: () => wardMap,
    getSeasonality: () => 1.0,
    getMonthlyOccupancy: () => 65.0,
  };

  loadIntoContext(ctx, "game/js/state.js", "GameState");
  loadIntoContext(ctx, "game/js/engine.js", "Engine");
  return ctx;
}

function buyWithLoan(ctx, ward, typeId) {
  const ptype = ctx.CONFIG.PROPERTY_TYPES.find(t => t.id === typeId);
  const state = ctx.GameState.get();
  if (!ptype || !state) throw new Error("Invalid buy request");
  if (state.cash < ptype.cost) {
    ctx.GameState.takeLoan(ptype.cost - state.cash);
  }
  return ctx.GameState.addProperty(ward, typeId);
}

function testScopedEffects() {
  const ctx = makeContext(1);
  ctx.GameState.createNew();
  const state = ctx.GameState.get();
  const central = ctx.CONFIG.WARDS[1];
  const outer = ctx.CONFIG.WARDS[3];

  const p1 = buyWithLoan(ctx, central, "hostel");
  const p2 = buyWithLoan(ctx, outer, "hostel");

  state.activeEffects = [];
  const baseCentral = ctx.Engine.calcPropertyRevenue(p1, state);
  const baseOuter = ctx.Engine.calcPropertyRevenue(p2, state);

  state.activeEffects = [{
    eventId: "test",
    type: "occupancy_mult",
    value: 1.5,
    remainingQuarters: 1,
    scope: "central",
    targetWards: [p1.ward],
  }];

  const boostedCentral = ctx.Engine.calcPropertyRevenue(p1, state);
  const boostedOuter = ctx.Engine.calcPropertyRevenue(p2, state);

  assert(boostedCentral > baseCentral, "Scoped occupancy effect should boost target ward revenue");
  assert(boostedOuter === baseOuter, "Scoped occupancy effect should not impact non-target ward");
}

function testTaxIntegration() {
  const ctx = makeContext(2);
  ctx.GameState.createNew();
  const state = ctx.GameState.get();
  const ward = ctx.CONFIG.WARDS[1];
  const p = buyWithLoan(ctx, ward, "hostel");

  const baseExp = ctx.Engine.calcPropertyExpenses(p, state);
  state.wardDynamics[ward].taxMultiplier = 2.0;
  const raisedTaxExp = ctx.Engine.calcPropertyExpenses(p, state);
  assert(raisedTaxExp > baseExp, "Tax multiplier must increase property expenses");
}

function testLoanRateUsedForInterest() {
  const ctx = makeContext(3);
  ctx.GameState.createNew();
  const state = ctx.GameState.get();

  state.debt = 10_000_000;
  state.loanQuarterlyRate = 0.02;
  const report = ctx.Engine.advanceQuarter();
  assert(report.interest === 200000, "Interest must use state loanQuarterlyRate");
}

function runStrategy(ctx, strategy) {
  ctx.GameState.createNew();
  const state = ctx.GameState.get();
  const wardA = ctx.CONFIG.WARDS[1];
  const wardB = ctx.CONFIG.WARDS[2];

  for (let q = 0; q < 12; q++) {
    if (strategy === "conservative" && q === 0) buyWithLoan(ctx, wardA, "hostel");
    if (strategy === "balanced" && q === 0) buyWithLoan(ctx, wardA, "hostel");
    if (strategy === "balanced" && q === 3) buyWithLoan(ctx, wardB, "business");
    if (strategy === "aggressive" && q < 6) buyWithLoan(ctx, wardA, "minpaku");
    ctx.Engine.advanceQuarter();
    if (state.gameOver) break;
  }

  return {
    netWorth: ctx.GameState.getNetWorth(),
    quarters: state.quarterNumber,
    gameOver: state.gameOver,
  };
}

function testDeterministicStrategies() {
  const c1 = makeContext(999);
  const c2 = makeContext(999);

  const run1 = {
    conservative: runStrategy(c1, "conservative"),
    balanced: runStrategy(c1, "balanced"),
    aggressive: runStrategy(c1, "aggressive"),
  };
  const run2 = {
    conservative: runStrategy(c2, "conservative"),
    balanced: runStrategy(c2, "balanced"),
    aggressive: runStrategy(c2, "aggressive"),
  };

  for (const k of Object.keys(run1)) {
    assert(Number.isFinite(run1[k].netWorth), `${k} net worth must be finite`);
    assert(run1[k].quarters > 0, `${k} should progress at least one quarter`);
    assert(run1[k].netWorth === run2[k].netWorth, `${k} run should be deterministic with same seed`);
  }
}

function main() {
  const tests = [
    ["scoped effects", testScopedEffects],
    ["tax integration", testTaxIntegration],
    ["loan rate interest", testLoanRateUsedForInterest],
    ["deterministic strategies", testDeterministicStrategies],
  ];

  let passed = 0;
  for (const [name, fn] of tests) {
    fn();
    passed++;
    console.log(`[PASS] ${name}`);
  }
  console.log(`\n${passed}/${tests.length} tests passed`);
}

try {
  main();
} catch (err) {
  console.error(`[FAIL] ${err.message}`);
  process.exit(1);
}
