/* ===== UI Module =====
   DOM rendering: panels, modals, notifications, status bar. */

const UI = (() => {

  function formatYen(amount) {
    if (Math.abs(amount) >= 1_000_000) {
      return "¥" + (amount / 1_000_000).toFixed(1) + "M";
    }
    return "¥" + amount.toLocaleString();
  }

  function formatYenFull(amount) {
    return "¥" + amount.toLocaleString();
  }

  function formatPct(value, digits = 2) {
    return (value * 100).toFixed(digits) + "%";
  }

  // ===== Status Bar =====
  function updateStatusBar() {
    const state = GameState.get();
    if (!state) return;

    document.getElementById("turn-display").textContent =
      `${CONFIG.QUARTER_LABELS[state.quarter]} ${state.year}`;

    document.getElementById("stat-cash").textContent = formatYen(state.cash);
    document.getElementById("stat-debt").textContent = formatYen(state.debt);
    document.getElementById("stat-props").textContent = state.properties.length;
    document.getElementById("stat-revenue").textContent =
      formatYen(GameState.getLastQuarterRevenue());
    document.getElementById("stat-networth").textContent =
      formatYen(GameState.getNetWorth());

    // Color coding
    const cashEl = document.getElementById("stat-cash");
    cashEl.style.color = state.cash < 5_000_000 ? "var(--danger)" :
                         state.cash < 15_000_000 ? "var(--warning)" : "var(--success)";

    const debtEl = document.getElementById("stat-debt");
    debtEl.style.color = state.debt > 0 ? "var(--danger)" : "var(--text-primary)";
  }

  // ===== Ward Detail Panel =====
  function showWardDetail(ward) {
    const wd = GameData.getWard(ward);
    if (!wd) return;

    document.getElementById("context-placeholder").style.display = "none";
    document.getElementById("ward-detail").style.display = "block";

    document.getElementById("ward-name").textContent = `${wd.nameEn} (${ward})`;

    const effectiveADR = Engine.getEffectiveADR(ward);
    const effectiveOcc = Engine.getEffectiveOccupancy(ward);

    const stats = document.getElementById("ward-stats");
    stats.innerHTML = `
      <div class="stat-card">
        <div class="sc-label">ADR</div>
        <div class="sc-value">${formatYenFull(effectiveADR)}</div>
        <div class="sc-sub">per night</div>
      </div>
      <div class="stat-card">
        <div class="sc-label">Occupancy</div>
        <div class="sc-value">${effectiveOcc}%</div>
        <div class="sc-sub">annual avg</div>
      </div>
      <div class="stat-card">
        <div class="sc-label">Attractiveness</div>
        <div class="sc-value">${wd.attractiveness.toFixed(1)}</div>
        <div class="sc-sub">${getAttrLabel(wd.attractiveness)}</div>
      </div>
      <div class="stat-card">
        <div class="sc-label">Risk Score</div>
        <div class="sc-value" style="color:${getRiskColor(wd.riskScore)}">${wd.riskScore.toFixed(1)}</div>
        <div class="sc-sub">${wd.topRiskFactor}</div>
      </div>
      <div class="stat-card">
        <div class="sc-label">Facilities</div>
        <div class="sc-value">${wd.totalFacilities}</div>
        <div class="sc-sub">total supply</div>
      </div>
      <div class="stat-card">
        <div class="sc-label">Land Price</div>
        <div class="sc-value">${formatYen(wd.landPrice)}</div>
        <div class="sc-sub">per m²</div>
      </div>
      <div class="stat-card">
        <div class="sc-label">Alert Level</div>
        <div class="sc-value" style="color:${getAlertColor(wd.alertLevel)}">${wd.alertLevel}</div>
        <div class="sc-sub">regulatory</div>
      </div>
      <div class="stat-card">
        <div class="sc-label">Tourism Pull</div>
        <div class="sc-value">${(wd.tourismPull * 100).toFixed(0)}%</div>
        <div class="sc-sub">visitor draw</div>
      </div>
    `;

    // Properties in this ward
    const props = GameState.getPropertiesInWard(ward);
    const propList = document.getElementById("property-list");

    if (props.length === 0) {
      propList.innerHTML = '<div class="no-properties">No properties here yet.</div>';
    } else {
      propList.innerHTML = props.map(p => {
        const rev = Engine.calcPropertyRevenue(p, GameState.get());
        let statusTag = "";
        if (p.renovating) statusTag = ' <span style="color:var(--warning)">[Renovating]</span>';
        if (p.converting) statusTag = ' <span style="color:var(--warning)">[Converting]</span>';
        return `
          <div class="property-card" data-prop-id="${p.id}">
            <div class="pc-name">${p.typeName}${statusTag}</div>
            <div class="pc-type">${p.units} units | ADR x${p.adrMult.toFixed(2)}</div>
            <div class="pc-revenue">Est. ${formatYen(rev)}/quarter</div>
          </div>
        `;
      }).join("");

      // Click handlers for property cards
      propList.querySelectorAll(".property-card").forEach(card => {
        card.addEventListener("click", () => {
          const propId = parseInt(card.getAttribute("data-prop-id"));
          showPropertyModal(propId);
        });
      });
    }

    // Buy button
    document.getElementById("btn-buy").onclick = () => showBuyModal(ward);
  }

  function getAttrLabel(score) {
    if (score >= 70) return "High";
    if (score >= 50) return "Moderate";
    return "Low";
  }

  function getRiskColor(score) {
    if (score >= 65) return "var(--danger)";
    if (score >= 55) return "var(--warning)";
    return "var(--success)";
  }

  function getAlertColor(level) {
    if (level === "high") return "var(--danger)";
    if (level === "moderate") return "var(--warning)";
    return "var(--success)";
  }

  // ===== Modals =====
  function openModal(title, bodyHtml, footerHtml) {
    document.getElementById("modal-title").textContent = title;
    document.getElementById("modal-body").innerHTML = bodyHtml;
    document.getElementById("modal-footer").innerHTML = footerHtml || "";
    document.getElementById("modal-overlay").style.display = "flex";
  }

  function closeModal() {
    document.getElementById("modal-overlay").style.display = "none";
  }

  // ===== Buy Modal =====
  function showBuyModal(ward) {
    const state = GameState.get();
    const wd = GameData.getWard(ward);

    let body = `<p style="margin-bottom:12px;color:var(--text-secondary)">Choose a property type to purchase in <strong>${wd.nameEn}</strong>:</p>`;

    for (const ptype of CONFIG.PROPERTY_TYPES) {
      const draft = {
        ward,
        typeId: ptype.id,
        purchaseCost: ptype.cost,
        units: ptype.units,
        adrMult: ptype.adrMult,
        occMult: ptype.occMult,
        opexPerUnit: ptype.opexPerUnit,
        renovating: false,
        converting: false,
      };
      const projection = Engine.getPropertyQuarterBreakdown(draft, state);
      const projected = projection.totalRevenue;
      const quarterlyCosts = projection.totalExpenses;
      const quarterlyNet = projected - quarterlyCosts;
      const canAfford = state.cash >= ptype.cost;
      const maxLoan = state.cash * CONFIG.MAX_LOAN_RATIO - state.debt;
      const canLoan = state.cash + maxLoan >= ptype.cost;

      body += `
        <div class="buy-option" data-type="${ptype.id}" ${!canAfford && !canLoan ? 'style="opacity:0.5"' : ""}>
          <div class="bo-name">${ptype.name}</div>
          <div class="bo-details">${ptype.units} units | ${ptype.description}</div>
          <div class="bo-cost">Cost: ${formatYenFull(ptype.cost)}</div>
          <div class="bo-projected" style="color:${quarterlyNet > 0 ? 'var(--success)' : 'var(--danger)'}">
            Est. ${formatYen(quarterlyNet)}/quarter net (${formatYen(projected)} rev - ${formatYen(quarterlyCosts)} costs incl. tax)
          </div>
          ${!canAfford && canLoan ? '<div class="bo-cant-afford">Requires loan</div>' : ""}
          ${!canAfford && !canLoan ? '<div class="bo-cant-afford">Cannot afford</div>' : ""}
        </div>
      `;
    }

    openModal(`Buy in ${wd.nameEn}`, body, "");

    // Click handlers
    document.querySelectorAll(".buy-option").forEach(opt => {
      opt.addEventListener("click", () => {
        const typeId = opt.getAttribute("data-type");
        const ptype = CONFIG.PROPERTY_TYPES.find(t => t.id === typeId);
        if (!ptype) return;

        const canAfford = state.cash >= ptype.cost;
        const maxLoan = state.cash * CONFIG.MAX_LOAN_RATIO - state.debt;

        if (!canAfford && state.cash + maxLoan < ptype.cost) {
          toast("Cannot afford this property", "error");
          return;
        }

        // Deselect others, select this
        document.querySelectorAll(".buy-option").forEach(o => o.classList.remove("selected"));
        opt.classList.add("selected");

        // Show confirm footer
        let loanNeeded = 0;
        if (!canAfford) {
          loanNeeded = ptype.cost - state.cash;
        }

        let footerHtml = "";
        if (loanNeeded > 0) {
          footerHtml = `
            <span style="color:var(--warning);font-size:13px;margin-right:auto">
              Loan of ${formatYenFull(loanNeeded)} required (${(CONFIG.LOAN_QUARTERLY_RATE * 400).toFixed(0)}% annual interest)
            </span>
            <button class="btn btn-success" id="btn-confirm-buy">Buy with Loan</button>
            <button class="btn" id="btn-cancel-buy">Cancel</button>
          `;
        } else {
          footerHtml = `
            <button class="btn btn-success" id="btn-confirm-buy">Confirm Purchase</button>
            <button class="btn" id="btn-cancel-buy">Cancel</button>
          `;
        }

        document.getElementById("modal-footer").innerHTML = footerHtml;

        document.getElementById("btn-confirm-buy").onclick = () => {
          if (loanNeeded > 0) {
            GameState.takeLoan(loanNeeded);
          }
          const prop = GameState.addProperty(ward, typeId);
          if (prop) {
            closeModal();
            toast(`Purchased ${ptype.name} in ${wd.nameEn}`, "success");
            showWardDetail(ward);
            updateStatusBar();
            GameMap.updateColors();
          }
        };

        document.getElementById("btn-cancel-buy").onclick = closeModal;
      });
    });
  }

  // ===== Property Detail Modal =====
  function showPropertyModal(propId) {
    const state = GameState.get();
    const prop = state.properties.find(p => p.id === propId);
    if (!prop) return;

    const wd = GameData.getWard(prop.ward);
    const breakdown = Engine.getPropertyQuarterBreakdown(prop, state);
    const rev = breakdown.totalRevenue;
    const exp = breakdown.totalExpenses;
    const salePrice = Engine.getSalePrice(prop);

    let body = `
      <div class="stat-grid">
        <div class="stat-card">
          <div class="sc-label">Type</div>
          <div class="sc-value" style="font-size:15px">${prop.typeName}</div>
        </div>
        <div class="stat-card">
          <div class="sc-label">Ward</div>
          <div class="sc-value" style="font-size:15px">${wd.nameEn}</div>
        </div>
        <div class="stat-card">
          <div class="sc-label">Units</div>
          <div class="sc-value">${prop.units}</div>
        </div>
        <div class="stat-card">
          <div class="sc-label">ADR Mult</div>
          <div class="sc-value">x${prop.adrMult.toFixed(2)}</div>
        </div>
        <div class="stat-card">
          <div class="sc-label">Est. Revenue</div>
          <div class="sc-value" style="color:var(--success)">${formatYen(rev)}/q</div>
        </div>
        <div class="stat-card">
          <div class="sc-label">Est. Expenses</div>
          <div class="sc-value" style="color:var(--danger)">${formatYen(exp)}/q</div>
        </div>
        <div class="stat-card">
          <div class="sc-label">Tax Portion</div>
          <div class="sc-value" style="color:var(--warning)">${formatYen(breakdown.totalTax)}/q</div>
        </div>
        <div class="stat-card">
          <div class="sc-label">Total Revenue</div>
          <div class="sc-value">${formatYen(prop.totalRevenue)}</div>
        </div>
        <div class="stat-card">
          <div class="sc-label">Sale Value</div>
          <div class="sc-value" style="color:var(--warning)">${formatYen(salePrice)}</div>
        </div>
      </div>
    `;

    if (breakdown.months.length > 0) {
      body += `
        <div class="report-section">
          <h3>Quarter Formula Breakdown</h3>
          ${breakdown.months.map(m => `
            <div class="report-row">
              <span class="rr-label">M${m.month}: Occ ${m.occPct}% | ADR ${formatYenFull(m.adr)} | Nights ${m.occupiedNights}</span>
              <span class="rr-value">${formatYenFull(m.revenue - m.opex - m.tax)}</span>
            </div>
          `).join("")}
          <div class="report-row">
            <span class="rr-label">Occupancy effect (ward-scoped)</span>
            <span class="rr-value">${formatPct(Engine.getEffectiveOccupancy(prop.ward) / (wd.occupancy || 1), 1)}</span>
          </div>
          <div class="report-row">
            <span class="rr-label">ADR effect (ward-scoped)</span>
            <span class="rr-value">${formatPct(Engine.getEffectiveADR(prop.ward) / (wd.adr || 1), 1)}</span>
          </div>
        </div>
      `;
    }

    // Sparkline of quarterly history
    if (prop.quarterlyHistory.length > 1) {
      body += renderSparkline(prop.quarterlyHistory);
    }

    let footer = "";
    if (!prop.renovating && !prop.converting) {
      footer = `
        ${!prop.renovated ? `<button class="btn btn-primary btn-small" id="btn-renovate">Renovate (${formatYen(CONFIG.RENOVATION.cost)})</button>` : ""}
        <button class="btn btn-small" id="btn-convert">Convert</button>
        <button class="btn btn-sell btn-small" id="btn-sell-prop">Sell for ${formatYen(salePrice)}</button>
        <button class="btn btn-small" id="btn-close-prop">Close</button>
      `;
    } else {
      footer = `<button class="btn btn-small" id="btn-close-prop">Close</button>`;
    }

    openModal(prop.typeName, body, footer);

    // Wire buttons
    const sellBtn = document.getElementById("btn-sell-prop");
    if (sellBtn) {
      sellBtn.onclick = () => {
        const removed = GameState.removeProperty(propId);
        if (removed) {
          state.cash += salePrice;
          closeModal();
          toast(`Sold ${removed.typeName} for ${formatYenFull(salePrice)}`, "success");
          showWardDetail(removed.ward);
          updateStatusBar();
          GameMap.updateColors();
        }
      };
    }

    const renBtn = document.getElementById("btn-renovate");
    if (renBtn) {
      renBtn.onclick = () => {
        if (state.cash < CONFIG.RENOVATION.cost) {
          toast("Not enough cash for renovation", "error");
          return;
        }
        state.cash -= CONFIG.RENOVATION.cost;
        prop.renovating = true;
        prop.renovationDoneQuarter = state.quarterNumber + CONFIG.RENOVATION.duration;
        closeModal();
        toast(`Renovation started on ${prop.typeName} — done in ${CONFIG.RENOVATION.duration} quarter(s)`, "info");
        showWardDetail(prop.ward);
        updateStatusBar();
      };
    }

    const convertBtn = document.getElementById("btn-convert");
    if (convertBtn) {
      convertBtn.onclick = () => {
        closeModal();
        showConvertModal(propId);
      };
    }

    const closeBtn = document.getElementById("btn-close-prop");
    if (closeBtn) closeBtn.onclick = closeModal;
  }

  function showConvertModal(propId) {
    const state = GameState.get();
    const prop = state.properties.find(p => p.id === propId);
    if (!prop || prop.converting || prop.renovating) return;

    const options = CONFIG.PROPERTY_TYPES.filter(t => t.id !== prop.typeId);
    const body = `
      <p style="margin-bottom:12px;color:var(--text-secondary)">
        Convert <strong>${prop.typeName}</strong> in <strong>${CONFIG.WARD_EN[prop.ward]}</strong>.
      </p>
      ${options.map(ptype => {
        const cost = Math.round(ptype.cost * CONFIG.CONVERSION_COST_RATIO);
        const draft = {
          ward: prop.ward,
          typeId: ptype.id,
          purchaseCost: ptype.cost,
          units: ptype.units,
          adrMult: ptype.adrMult,
          occMult: ptype.occMult,
          opexPerUnit: ptype.opexPerUnit,
          renovating: false,
          converting: false,
        };
        const projection = Engine.getPropertyQuarterBreakdown(draft, state);
        return `
          <div class="buy-option" data-convert-type="${ptype.id}" data-convert-cost="${cost}">
            <div class="bo-name">${ptype.name}</div>
            <div class="bo-details">${ptype.units} units | ${ptype.description}</div>
            <div class="bo-cost">Conversion Cost: ${formatYenFull(cost)}</div>
            <div class="bo-projected">Projected net after conversion: ${formatYen(projection.totalRevenue - projection.totalExpenses)}/q</div>
          </div>
        `;
      }).join("")}
    `;

    openModal("Convert Property", body, '<button class="btn" id="btn-cancel-convert">Cancel</button>');
    document.getElementById("btn-cancel-convert").onclick = closeModal;

    document.querySelectorAll("[data-convert-type]").forEach(el => {
      el.addEventListener("click", () => {
        const typeId = el.getAttribute("data-convert-type");
        const cost = parseInt(el.getAttribute("data-convert-cost"));
        if (state.cash < cost) {
          toast("Not enough cash to convert", "error");
          return;
        }

        state.cash -= cost;
        prop.converting = true;
        prop.convertTargetType = typeId;
        prop.convertDoneQuarter = state.quarterNumber + CONFIG.CONVERSION_DURATION;
        closeModal();
        toast(`Conversion started. Completion in ${CONFIG.CONVERSION_DURATION} quarter(s).`, "info");
        showWardDetail(prop.ward);
        updateStatusBar();
      });
    });
  }

  // ===== Quarter Report Modal =====
  function showQuarterReport(report) {
    let body = "";

    // Events
    if (report.events.length > 0) {
      body += '<div class="report-section"><h3>Events</h3>';
      for (const evt of report.events) {
        body += `
          <div class="event-card ${evt.sentiment}">
            <div class="ec-name">${evt.name}</div>
            <div class="ec-desc">${evt.description}</div>
            ${evt.impact ? `<div class="ec-impact">${evt.impact}</div>` : ""}
          </div>
        `;
      }
      body += "</div>";
    }

    // Revenue breakdown
    body += '<div class="report-section"><h3>Income Statement</h3>';

    if (report.propertyReports.length > 0) {
      for (const pr of report.propertyReports) {
        const wardEn = CONFIG.WARD_EN[pr.ward] || pr.ward;
        body += `
          <div class="report-row positive">
            <span class="rr-label">${pr.name} (${wardEn})</span>
            <span class="rr-value">${formatYenFull(pr.revenue)}</span>
          </div>
        `;
      }
    }

    const totalTax = report.propertyReports.reduce((sum, p) => sum + (p.tax || 0), 0);
    const totalOpex = report.propertyReports.reduce((sum, p) => sum + (p.opex || 0), 0);

    body += `
      <div class="report-row positive total">
        <span class="rr-label">Total Revenue</span>
        <span class="rr-value">${formatYenFull(report.revenue)}</span>
      </div>
      <div class="report-row negative">
        <span class="rr-label">Operating Expenses</span>
        <span class="rr-value">-${formatYenFull(totalOpex)}</span>
      </div>
      <div class="report-row negative">
        <span class="rr-label">Accommodation Tax</span>
        <span class="rr-value">-${formatYenFull(totalTax)}</span>
      </div>
    `;

    if (report.interest > 0) {
      body += `
        <div class="report-row negative">
          <span class="rr-label">Interest on Debt</span>
          <span class="rr-value">-${formatYenFull(report.interest)}</span>
        </div>
      `;
    }
    if (report.debtStressPenalty > 0) {
      body += `
        <div class="report-row negative">
          <span class="rr-label">Leverage Stress Penalty</span>
          <span class="rr-value">-${formatYenFull(report.debtStressPenalty)}</span>
        </div>
      `;
    }

    const netClass = report.netIncome >= 0 ? "positive" : "negative";
    body += `
      <div class="report-row ${netClass} total">
        <span class="rr-label">Net Income</span>
        <span class="rr-value">${report.netIncome >= 0 ? "+" : ""}${formatYenFull(report.netIncome)}</span>
      </div>
    `;
    body += "</div>";

    // Portfolio summary
    const state = GameState.get();
    body += `
      <div class="report-section"><h3>Portfolio</h3>
        <div class="report-row">
          <span class="rr-label">Cash</span>
          <span class="rr-value">${formatYenFull(state.cash)}</span>
        </div>
        <div class="report-row">
          <span class="rr-label">Debt</span>
          <span class="rr-value">${formatYenFull(state.debt)}</span>
        </div>
        <div class="report-row">
          <span class="rr-label">Properties</span>
          <span class="rr-value">${state.properties.length}</span>
        </div>
        <div class="report-row total">
          <span class="rr-label">Net Worth</span>
          <span class="rr-value">${formatYenFull(GameState.getNetWorth())}</span>
        </div>
      </div>
    `;

    const footer = '<button class="btn btn-accent" id="btn-close-report">Continue</button>';
    openModal(`${CONFIG.QUARTER_LABELS[report.quarter]} ${report.year} Report`, body, footer);

    document.getElementById("btn-close-report").onclick = closeModal;
  }

  function showDebtModal() {
    const state = GameState.get();
    const maxAdditional = Math.max(0, state.cash * CONFIG.MAX_LOAN_RATIO - state.debt);
    const annualRate = (state.loanQuarterlyRate * 400).toFixed(2);
    const refiFee = Math.round(state.debt * 0.01);
    const newRate = Math.max(0.0025, state.loanQuarterlyRate - 0.0025);

    const body = `
      <div class="stat-grid">
        <div class="stat-card">
          <div class="sc-label">Outstanding Debt</div>
          <div class="sc-value">${formatYenFull(state.debt)}</div>
        </div>
        <div class="stat-card">
          <div class="sc-label">Quarterly Interest Rate</div>
          <div class="sc-value">${state.loanQuarterlyRate.toFixed(4)}</div>
          <div class="sc-sub">${annualRate}% annualized</div>
        </div>
        <div class="stat-card">
          <div class="sc-label">Max Additional Borrowing</div>
          <div class="sc-value">${formatYenFull(maxAdditional)}</div>
        </div>
      </div>
      <div class="loan-input-group">
        <input id="debt-amount" type="number" min="0" step="100000" value="1000000" />
      </div>
      <div class="loan-info">Borrow increases cash and debt. Repay reduces both.</div>
    `;

    const footer = `
      <button class="btn btn-success" id="btn-borrow">Borrow</button>
      <button class="btn" id="btn-repay">Repay</button>
      ${!state.refiUsed && state.debt > 0 ? `<button class="btn btn-primary" id="btn-refi">Refinance (fee ${formatYen(refiFee)})</button>` : ""}
      <button class="btn" id="btn-close-debt">Close</button>
    `;

    openModal("Debt Management", body, footer);

    const getAmt = () => Math.max(0, parseInt(document.getElementById("debt-amount").value || "0"));

    document.getElementById("btn-borrow").onclick = () => {
      const actual = GameState.takeLoan(getAmt());
      if (actual <= 0) {
        toast("No borrowing capacity available", "warning");
        return;
      }
      updateStatusBar();
      toast(`Borrowed ${formatYenFull(actual)}`, "success");
    };

    document.getElementById("btn-repay").onclick = () => {
      const actual = GameState.payDebt(getAmt());
      if (actual <= 0) {
        toast("Unable to repay that amount", "warning");
        return;
      }
      updateStatusBar();
      toast(`Repaid ${formatYenFull(actual)}`, "success");
    };

    const refiBtn = document.getElementById("btn-refi");
    if (refiBtn) {
      refiBtn.onclick = () => {
        if (state.cash < refiFee) {
          toast("Not enough cash to refinance", "error");
          return;
        }
        state.cash -= refiFee;
        state.loanQuarterlyRate = newRate;
        state.refiUsed = true;
        updateStatusBar();
        closeModal();
        toast(`Refinanced debt. New quarterly rate: ${state.loanQuarterlyRate.toFixed(4)}`, "success");
      };
    }

    document.getElementById("btn-close-debt").onclick = closeModal;
  }

  // ===== Game Over Modal =====
  function showGameOver(reason) {
    const state = GameState.get();
    const title = reason === "win" ? "Victory!" : "Bankruptcy";
    const color = reason === "win" ? "var(--success)" : "var(--danger)";

    const body = `
      <div style="text-align:center;padding:20px 0">
        <div style="font-size:48px;margin-bottom:16px">${reason === "win" ? "🏆" : "📉"}</div>
        <div style="font-size:24px;font-weight:700;color:${color};margin-bottom:8px">
          ${reason === "win" ? "You Built an Empire!" : "You Went Bankrupt"}
        </div>
        <div style="color:var(--text-secondary);margin-bottom:20px">
          ${reason === "win"
            ? `Reached ¥${(CONFIG.WIN_NET_WORTH / 1_000_000).toFixed(0)}M net worth in ${state.quarterNumber} quarters.`
            : `Ran out of funds after ${state.quarterNumber} quarters.`}
        </div>
        <div class="stat-grid" style="max-width:300px;margin:0 auto">
          <div class="stat-card">
            <div class="sc-label">Quarters Played</div>
            <div class="sc-value">${state.quarterNumber}</div>
          </div>
          <div class="stat-card">
            <div class="sc-label">Properties Owned</div>
            <div class="sc-value">${state.properties.length}</div>
          </div>
        </div>
      </div>
    `;

    const footer = '<button class="btn btn-accent" id="btn-new-game">New Game</button>';
    openModal(title, body, footer);

    document.getElementById("btn-new-game").onclick = () => {
      closeModal();
      GameState.deleteSave();
      GameState.createNew();
      updateStatusBar();
      GameMap.updateColors();
      document.getElementById("context-placeholder").style.display = "flex";
      document.getElementById("ward-detail").style.display = "none";
    };
  }

  // ===== Toast Notifications =====
  function toast(message, type = "info") {
    const container = document.getElementById("toast-container");
    const el = document.createElement("div");
    el.className = `toast ${type}`;
    el.textContent = message;
    container.appendChild(el);

    setTimeout(() => {
      el.style.animation = "fadeOut 0.3s ease-in forwards";
      setTimeout(() => el.remove(), 300);
    }, 3000);
  }

  // ===== Sparkline =====
  function renderSparkline(history) {
    if (history.length < 2) return "";

    const values = history.map(h => h.rev - h.exp);
    const maxVal = Math.max(...values.map(Math.abs), 1);
    const width = 280;
    const height = 50;
    const step = width / (values.length - 1);

    let pathD = "";
    values.forEach((v, i) => {
      const x = i * step;
      const y = height / 2 - (v / maxVal) * (height / 2 - 4);
      pathD += (i === 0 ? "M" : "L") + ` ${x.toFixed(1)} ${y.toFixed(1)}`;
    });

    const lastVal = values[values.length - 1];
    const lineColor = lastVal >= 0 ? "var(--success)" : "var(--danger)";

    return `
      <div class="sparkline-container">
        <h4>Net Income Trend</h4>
        <svg viewBox="0 0 ${width} ${height}" class="sparkline-canvas">
          <line x1="0" y1="${height/2}" x2="${width}" y2="${height/2}"
                stroke="var(--border)" stroke-width="0.5" stroke-dasharray="3,3"/>
          <path d="${pathD}" fill="none" stroke="${lineColor}" stroke-width="2"/>
        </svg>
      </div>
    `;
  }

  return {
    updateStatusBar, showWardDetail, showQuarterReport, showGameOver,
    showBuyModal, showPropertyModal, showDebtModal, openModal, closeModal, toast,
    formatYen, formatYenFull,
  };
})();
