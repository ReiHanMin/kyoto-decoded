/* ===== State Manager =====
   Manages game state, save/load to localStorage. */

const GameState = (() => {
  const SAVE_KEY = "kyoto_tycoon_save";

  let state = null;

  function createNew() {
    state = {
      cash: CONFIG.STARTING_CASH,
      debt: 0,
      loanQuarterlyRate: CONFIG.LOAN_QUARTERLY_RATE,
      refiUsed: false,
      properties: [],
      year: 2026,
      quarter: 1,
      quarterNumber: 0,
      reputation: 50,
      history: [],
      firedOneTimeEvents: [],
      activeEffects: [],       // { eventId, type, value, remainingQuarters, scope, targetWards }
      wardDynamics: {},        // Per-ward runtime modifiers (adr drift, supply changes, etc.)
      gameOver: false,
      gameOverReason: null,
      nextPropertyId: 1,
    };

    // Initialize ward dynamics from base data
    for (const ward of CONFIG.WARDS) {
      const wd = GameData.getWard(ward);
      state.wardDynamics[ward] = {
        adrModifier: 1.0,
        occModifier: 1.0,
        supplyGrown: 0,
        landPriceModifier: 1.0,
        attractivenessBonus: 0,
        taxMultiplier: 1.0,
      };
    }

    return state;
  }

  function get() { return state; }

  function addProperty(ward, typeId) {
    const ptype = CONFIG.PROPERTY_TYPES.find(t => t.id === typeId);
    if (!ptype) return null;

    const prop = {
      id: state.nextPropertyId++,
      ward,
      typeId,
      typeName: ptype.name,
      units: ptype.units,
      adrMult: ptype.adrMult,
      occMult: ptype.occMult,
      opexPerUnit: ptype.opexPerUnit,
      purchaseCost: ptype.cost,
      purchaseQuarter: state.quarterNumber,
      renovated: false,
      renovating: false,
      renovationDoneQuarter: null,
      converting: false,
      convertTargetType: null,
      convertDoneQuarter: null,
      totalRevenue: 0,
      totalExpenses: 0,
      quarterlyHistory: [],
    };

    state.properties.push(prop);
    state.cash -= ptype.cost;
    return prop;
  }

  function removeProperty(propId) {
    const idx = state.properties.findIndex(p => p.id === propId);
    if (idx === -1) return null;
    return state.properties.splice(idx, 1)[0];
  }

  function getPropertiesInWard(ward) {
    return state.properties.filter(p => p.ward === ward);
  }

  function getNetWorth() {
    const assetValue = state.properties.reduce((sum, p) => {
      const ptype = CONFIG.PROPERTY_TYPES.find(t => t.id === p.typeId);
      return sum + (ptype ? ptype.cost : 0);
    }, 0);
    return state.cash + assetValue - state.debt;
  }

  function getLastQuarterRevenue() {
    if (state.history.length === 0) return 0;
    return state.history[state.history.length - 1].netIncome || 0;
  }

  function takeLoan(amount) {
    const maxLoan = state.cash * CONFIG.MAX_LOAN_RATIO - state.debt;
    const actual = Math.min(amount, Math.max(0, maxLoan));
    state.debt += actual;
    state.cash += actual;
    return actual;
  }

  function payDebt(amount) {
    const actual = Math.min(amount, state.debt, state.cash);
    state.debt -= actual;
    state.cash -= actual;
    return actual;
  }

  function save() {
    try {
      localStorage.setItem(SAVE_KEY, JSON.stringify(state));
      return true;
    } catch {
      return false;
    }
  }

  function load() {
    try {
      const raw = localStorage.getItem(SAVE_KEY);
      if (!raw) return false;
      state = JSON.parse(raw);
      // Backward compatibility for older saves
      if (typeof state.loanQuarterlyRate !== "number") {
        state.loanQuarterlyRate = CONFIG.LOAN_QUARTERLY_RATE;
      }
      if (typeof state.refiUsed !== "boolean") {
        state.refiUsed = false;
      }
      return true;
    } catch {
      return false;
    }
  }

  function hasSave() {
    return !!localStorage.getItem(SAVE_KEY);
  }

  function deleteSave() {
    localStorage.removeItem(SAVE_KEY);
  }

  return {
    createNew, get, addProperty, removeProperty, getPropertiesInWard,
    getNetWorth, getLastQuarterRevenue, takeLoan, payDebt,
    save, load, hasSave, deleteSave,
  };
})();
