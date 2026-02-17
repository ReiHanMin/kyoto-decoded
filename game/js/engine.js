/* ===== Game Engine =====
   Core simulation: revenue calculation, turn progression, events, market dynamics. */

const Engine = (() => {
  function getQuarterMonths(state) {
    return CONFIG.QUARTER_MONTHS[state.quarter] || [1, 2, 3];
  }

  function isTaxRevisionActive(state) {
    // Approximation at quarterly granularity: revised tax from Q2 2026 onward.
    return state.year > 2026 || (state.year === 2026 && state.quarter >= 2);
  }

  function getWardTaxPerNight(ward, state) {
    const wd = GameData.getWard(ward);
    const dyn = state.wardDynamics[ward];
    if (!wd || !dyn) return 0;
    const baseTax = isTaxRevisionActive(state) ? (wd.tax2026 ?? wd.taxCurrent ?? 0) : (wd.taxCurrent ?? 0);
    return baseTax * dyn.taxMultiplier;
  }

  function getAssetBookValue(state) {
    return state.properties.reduce((sum, p) => {
      const ptype = CONFIG.PROPERTY_TYPES.find(t => t.id === p.typeId);
      return sum + (ptype ? ptype.cost : (p.purchaseCost || 0));
    }, 0);
  }

  /**
   * Calculate quarterly revenue for a single property.
   * Revenue = sum over 3 months of: units * occupancy * occMult * ADR * adrMult * seasonality
   */
  function calcPropertyRevenue(prop, state) {
    return getPropertyQuarterBreakdown(prop, state).totalRevenue;
  }

  /**
   * Calculate quarterly expenses for a property.
   */
  function calcPropertyExpenses(prop, state) {
    return getPropertyQuarterBreakdown(prop, state).totalExpenses;
  }

  /**
   * Get combined multiplier from active effects of a given type.
   */
  function getEffectMult(state, effectType, ward = null) {
    let mult = 1.0;
    for (const eff of state.activeEffects) {
      const appliesToWard = !ward || !Array.isArray(eff.targetWards) || eff.targetWards.includes(ward);
      if (eff.type === effectType && appliesToWard) {
        mult *= eff.value;
      }
    }
    return mult;
  }

  function getPropertyQuarterBreakdown(prop, state) {
    const ward = GameData.getWard(prop.ward);
    const dyn = state.wardDynamics[prop.ward];
    const months = getQuarterMonths(state);

    if (!ward || !dyn) {
      return {
        months: [],
        totalRevenue: 0,
        totalExpenses: 0,
        totalOpex: 0,
        totalTax: 0,
      };
    }

    if (prop.converting || prop.renovating) {
      const modeMultiplier = prop.converting ? 0.3 : 0.5;
      const totalOpex = prop.opexPerUnit * prop.units * 3 * modeMultiplier;
      return {
        months: [],
        totalRevenue: 0,
        totalExpenses: Math.round(totalOpex),
        totalOpex: Math.round(totalOpex),
        totalTax: 0,
      };
    }

    let totalRevenue = 0;
    let totalOpex = 0;
    let totalTax = 0;
    const taxPerNight = getWardTaxPerNight(prop.ward, state);
    const monthRows = [];

    const riskExcess = Math.max(0, (ward.riskScore || 0) - CONFIG.RISK_THRESHOLD);
    const riskOccFactor = Math.max(0.65, 1 - riskExcess * CONFIG.RISK_OCC_PENALTY_PER_POINT);
    const riskOpexFactor = 1 + riskExcess * CONFIG.RISK_OPEX_PER_POINT;

    for (const month of months) {
      const baseOcc = GameData.getMonthlyOccupancy(month) / 100;
      const wardOccMod = ward.occupancy / 65.0; // Normalize to city average
      const seasonality = GameData.getSeasonality(month);

      const effectiveOcc = Math.min(
        baseOcc * wardOccMod * prop.occMult * dyn.occModifier * getEffectMult(state, "occupancy_mult", prop.ward),
        0.98
      ) * riskOccFactor;
      const effectiveADR = ward.adr * prop.adrMult * dyn.adrModifier *
                           getEffectMult(state, "adr_mult", prop.ward) * seasonality;

      const occupiedNights = prop.units * effectiveOcc * 30;
      const monthlyRevenue = occupiedNights * effectiveADR;
      const monthlyOpex = prop.opexPerUnit * prop.units * riskOpexFactor;
      const monthlyTax = occupiedNights * taxPerNight;

      totalRevenue += monthlyRevenue;
      totalOpex += monthlyOpex;
      totalTax += monthlyTax;
      monthRows.push({
        month,
        occPct: Math.round(effectiveOcc * 1000) / 10,
        adr: Math.round(effectiveADR),
        occupiedNights: Math.round(occupiedNights),
        revenue: Math.round(monthlyRevenue),
        opex: Math.round(monthlyOpex),
        tax: Math.round(monthlyTax),
      });
    }

    const fixedQuarterlyOpex = (prop.purchaseCost || 0) * CONFIG.BASE_FIXED_OPEX_RATE_Q * riskOpexFactor;
    totalOpex += fixedQuarterlyOpex;

    return {
      months: monthRows,
      totalRevenue: Math.round(totalRevenue),
      totalExpenses: Math.round(totalOpex + totalTax),
      totalOpex: Math.round(totalOpex),
      totalTax: Math.round(totalTax),
    };
  }

  /**
   * Process a full quarter turn. Returns a report object.
   */
  function advanceQuarter() {
    const state = GameState.get();
    if (state.gameOver) return null;

    const report = {
      year: state.year,
      quarter: state.quarter,
      quarterNumber: state.quarterNumber,
      revenue: 0,
      expenses: 0,
      interest: 0,
      debtStressPenalty: 0,
      netIncome: 0,
      events: [],
      propertyReports: [],
    };

    // 1. Collect revenue & pay expenses for each property
    for (const prop of state.properties) {
      const breakdown = getPropertyQuarterBreakdown(prop, state);
      const rev = breakdown.totalRevenue;
      const exp = breakdown.totalExpenses;

      prop.totalRevenue += rev;
      prop.totalExpenses += exp;
      prop.quarterlyHistory.push({ q: state.quarterNumber, rev, exp });
      if (prop.quarterlyHistory.length > 12) prop.quarterlyHistory.shift();

      report.revenue += rev;
      report.expenses += exp;
      report.propertyReports.push({
        id: prop.id,
        name: prop.typeName,
        ward: prop.ward,
        revenue: rev,
        expenses: exp,
        opex: breakdown.totalOpex,
        tax: breakdown.totalTax,
      });
    }

    // 2. Interest on debt
    report.interest = Math.round(state.debt * (state.loanQuarterlyRate ?? CONFIG.LOAN_QUARTERLY_RATE));
    report.expenses += report.interest;

    // 2b. Additional penalty for high leverage
    const assets = getAssetBookValue(state);
    const debtRatio = assets > 0 ? state.debt / assets : 0;
    if (debtRatio > CONFIG.HIGH_DEBT_RATIO) {
      report.debtStressPenalty = Math.round(state.debt * CONFIG.HIGH_DEBT_PENALTY_Q);
      report.expenses += report.debtStressPenalty;
    }

    // 3. Net income
    report.netIncome = report.revenue - report.expenses;
    state.cash += report.netIncome;

    // 4. Process renovation/conversion completions
    for (const prop of state.properties) {
      if (prop.renovating && state.quarterNumber >= prop.renovationDoneQuarter) {
        prop.renovating = false;
        prop.renovated = true;
        prop.adrMult += CONFIG.RENOVATION.adrBoost;
        report.events.push({
          name: "Renovation Complete",
          description: `${prop.typeName} in ${CONFIG.WARD_EN[prop.ward]} renovation finished. ADR boosted.`,
          sentiment: "positive",
        });
      }
      if (prop.converting && state.quarterNumber >= prop.convertDoneQuarter) {
        const newType = CONFIG.PROPERTY_TYPES.find(t => t.id === prop.convertTargetType);
        if (newType) {
          prop.typeId = newType.id;
          prop.typeName = newType.name;
          prop.units = newType.units;
          prop.adrMult = newType.adrMult;
          prop.occMult = newType.occMult;
          prop.opexPerUnit = newType.opexPerUnit;
          prop.converting = false;
          prop.convertTargetType = null;
          report.events.push({
            name: "Conversion Complete",
            description: `Property in ${CONFIG.WARD_EN[prop.ward]} converted to ${newType.name}.`,
            sentiment: "positive",
          });
        }
      }
    }

    // 5. Generate random events
    const newEvents = generateEvents(state);
    for (const evt of newEvents) {
      applyEvent(evt, state);
      report.events.push({
        name: evt.name,
        description: evt.description,
        sentiment: evt.sentiment,
        impact: describeImpact(evt),
      });
    }

    // 6. Tick down active effects
    state.activeEffects = state.activeEffects.filter(eff => {
      if (eff.remainingQuarters === -1) return true; // Permanent
      eff.remainingQuarters--;
      return eff.remainingQuarters > 0;
    });

    // 7. Market dynamics
    updateMarketDynamics(state);

    // 8. Record history
    state.history.push({
      quarter: state.quarterNumber,
      year: state.year,
      q: state.quarter,
      revenue: report.revenue,
      expenses: report.expenses,
      netIncome: report.netIncome,
      cash: state.cash,
      netWorth: GameState.getNetWorth(),
      propertyCount: state.properties.length,
    });
    if (state.history.length > 40) state.history.shift();

    // 9. Advance quarter
    state.quarterNumber++;
    state.quarter++;
    if (state.quarter > 4) {
      state.quarter = 1;
      state.year++;
    }

    // 10. Check win/lose
    const netWorth = GameState.getNetWorth();
    if (netWorth < 0) {
      state.gameOver = true;
      state.gameOverReason = "bankruptcy";
    } else if (netWorth >= CONFIG.WIN_NET_WORTH) {
      state.gameOver = true;
      state.gameOverReason = "win";
    }

    return report;
  }

  /**
   * Generate random events for this quarter.
   */
  function generateEvents(state) {
    const events = [];
    const eligible = CONFIG.EVENTS.filter(e => {
      if (e.quarter !== null && e.quarter !== state.quarter) return false;
      if (e.oneTime && state.firedOneTimeEvents.includes(e.id)) return false;
      return true;
    });

    // Weight-based random selection — pick 0-2 events per quarter
    const totalWeight = eligible.reduce((s, e) => s + e.weight, 0);
    const eventCount = Math.random() < 0.35 ? 1 : (Math.random() < 0.15 ? 2 : 0);

    const picked = new Set();
    for (let i = 0; i < eventCount; i++) {
      let roll = Math.random() * totalWeight;
      for (const evt of eligible) {
        if (picked.has(evt.id)) continue;
        roll -= evt.weight;
        if (roll <= 0) {
          events.push(evt);
          picked.add(evt.id);
          if (evt.oneTime) state.firedOneTimeEvents.push(evt.id);
          break;
        }
      }
    }

    return events;
  }

  /**
   * Apply an event's impact to the game state.
   */
  function applyEvent(evt, state) {
    const impact = evt.impact;
    const targetWards = resolveScope(impact.scope, state);

    switch (impact.type) {
      case "occupancy_mult":
      case "adr_mult":
        state.activeEffects.push({
          eventId: evt.id,
          type: impact.type,
          value: impact.value,
          remainingQuarters: impact.duration,
          scope: impact.scope,
          targetWards,
        });
        break;

      case "minpaku_occ_penalty":
        // Permanently reduce occupancy multiplier for minpaku in target wards
        for (const prop of state.properties) {
          if (prop.typeId === "minpaku" && targetWards.includes(prop.ward)) {
            prop.occMult = Math.max(0.5, prop.occMult + impact.value);
          }
        }
        break;

      case "tax_increase":
        for (const ward of targetWards) {
          state.wardDynamics[ward].taxMultiplier *= impact.value;
        }
        break;

      case "supply_increase":
        for (const ward of targetWards) {
          state.wardDynamics[ward].occModifier *= (1.0 - impact.value);
        }
        break;

      case "attractiveness_boost":
        for (const ward of targetWards) {
          state.wardDynamics[ward].attractivenessBonus += impact.value;
        }
        break;
    }
  }

  /**
   * Resolve event scope to list of ward names.
   */
  function resolveScope(scope, state) {
    switch (scope) {
      case "all":
        return [...CONFIG.WARDS];
      case "central":
        return ["下京区", "中京区", "東山区", "上京区"];
      case "high_alert":
        return CONFIG.WARDS.filter(w => {
          const wd = GameData.getWard(w);
          return wd && wd.alertLevel === "high";
        });
      case "low_friction":
        // Pick the ward with lowest friction
        let minW = CONFIG.WARDS[0], minF = 100;
        for (const w of CONFIG.WARDS) {
          const wd = GameData.getWard(w);
          if (wd && wd.frictionPct < minF) { minF = wd.frictionPct; minW = w; }
        }
        return [minW];
      case "high_growth":
        // Pick the ward with highest growth ratio
        let maxW = CONFIG.WARDS[0], maxG = 0;
        for (const w of CONFIG.WARDS) {
          const wd = GameData.getWard(w);
          if (wd && wd.growthRatio > maxG) { maxG = wd.growthRatio; maxW = w; }
        }
        return [maxW];
      default:
        return [...CONFIG.WARDS];
    }
  }

  /**
   * Human-readable impact description.
   */
  function describeImpact(evt) {
    const i = evt.impact;
    const dur = i.duration === -1 ? "permanently" : `for ${i.duration} quarter(s)`;
    switch (i.type) {
      case "occupancy_mult":
        const occPct = Math.round((i.value - 1) * 100);
        return `${occPct > 0 ? "+" : ""}${occPct}% occupancy ${dur}`;
      case "adr_mult":
        const adrPct = Math.round((i.value - 1) * 100);
        return `${adrPct > 0 ? "+" : ""}${adrPct}% ADR ${dur}`;
      case "minpaku_occ_penalty":
        return `${Math.round(i.value * 100)}% minpaku occupancy ${dur}`;
      case "tax_increase":
        return `Tax rates x${i.value} ${dur}`;
      case "supply_increase":
        return `+${Math.round(i.value * 100)}% supply pressure ${dur}`;
      case "attractiveness_boost":
        return `+${i.value} attractiveness ${dur}`;
      default:
        return "";
    }
  }

  /**
   * Apply market dynamics between turns.
   */
  function updateMarketDynamics(state) {
    for (const ward of CONFIG.WARDS) {
      const dyn = state.wardDynamics[ward];
      const wd = GameData.getWard(ward);

      // ADR growth (~4% annually = ~1% quarterly)
      dyn.adrModifier *= 1 + CONFIG.ADR_ANNUAL_GROWTH / 4;

      // Land price drift ±1%
      const drift = 1 + (Math.random() * 2 - 1) * CONFIG.LAND_PRICE_QUARTERLY_DRIFT;
      dyn.landPriceModifier *= drift;

      // Supply growth creates slight occupancy pressure
      const quarterlyNewSupply = (wd.supplyYearly || 0) / 4;
      if (quarterlyNewSupply > 0 && wd.totalFacilities > 0) {
        const supplyGrowthRate = quarterlyNewSupply / wd.totalFacilities;
        dyn.supplyGrown += quarterlyNewSupply;
        // Small occupancy reduction from new supply
        dyn.occModifier *= (1.0 - supplyGrowthRate * CONFIG.SUPPLY_OCCUPANCY_PRESSURE);
        dyn.occModifier = Math.max(0.7, dyn.occModifier); // Floor
      }
    }
  }

  /**
   * Get the current effective ADR for a ward (with dynamics applied).
   */
  function getEffectiveADR(ward) {
    const wd = GameData.getWard(ward);
    const state = GameState.get();
    const dyn = state.wardDynamics[ward];
    return Math.round(wd.adr * dyn.adrModifier * getEffectMult(state, "adr_mult", ward));
  }

  /**
   * Get the current effective occupancy for a ward (annual average %).
   */
  function getEffectiveOccupancy(ward) {
    const wd = GameData.getWard(ward);
    const state = GameState.get();
    const dyn = state.wardDynamics[ward];
    return Math.round(wd.occupancy * dyn.occModifier * getEffectMult(state, "occupancy_mult", ward) * 10) / 10;
  }

  /**
   * Get sale price for a property.
   */
  function getSalePrice(prop) {
    const ptype = CONFIG.PROPERTY_TYPES.find(t => t.id === prop.typeId);
    if (!ptype) return 0;

    const wd = GameData.getWard(prop.ward);
    const state = GameState.get();
    const dyn = state.wardDynamics[prop.ward];

    // Base value = purchase cost
    let value = ptype.cost;

    // Attractiveness modifier
    const attractiveness = (wd.attractiveness + dyn.attractivenessBonus) / 100;
    const modifier = 0.85 + attractiveness * 0.30; // Range: 0.85 - 1.15

    // Renovation bonus
    if (prop.renovated) value *= 1.15;

    // Land price drift
    value *= dyn.landPriceModifier;

    return Math.round(value * modifier);
  }

  /**
   * Project quarterly revenue for a property type in a ward (for buy modal).
   */
  function projectRevenue(ward, typeId) {
    const ptype = CONFIG.PROPERTY_TYPES.find(t => t.id === typeId);
    if (!ptype) return 0;

    const wd = GameData.getWard(ward);
    const state = GameState.get();
    const months = getQuarterMonths(state);
    let total = 0;

    for (const month of months) {
      const baseOcc = GameData.getMonthlyOccupancy(month) / 100;
      const wardOccMod = wd.occupancy / 65.0;
      const seasonality = GameData.getSeasonality(month);
      const dyn = state.wardDynamics[ward];
      const effectiveOcc = Math.min(
        baseOcc * wardOccMod * ptype.occMult * dyn.occModifier * getEffectMult(state, "occupancy_mult", ward),
        0.98
      );
      const effectiveADR = wd.adr * ptype.adrMult * dyn.adrModifier *
                           getEffectMult(state, "adr_mult", ward) * seasonality;
      total += ptype.units * effectiveOcc * effectiveADR * 30;
    }

    return Math.round(total);
  }

  return {
    advanceQuarter, calcPropertyRevenue, calcPropertyExpenses,
    getEffectiveADR, getEffectiveOccupancy, getSalePrice, projectRevenue, getPropertyQuarterBreakdown,
  };
})();
