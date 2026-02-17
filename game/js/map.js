/* ===== Map Module =====
   SVG ward map interaction: hover, click, color-coding by mode. */

const GameMap = (() => {
  let selectedWard = null;
  let currentMode = "attractiveness";

  const COLOR_SCALES = {
    // Green gradient (low to high = good)
    attractiveness: [
      { threshold: 40, color: "#ef5350" },
      { threshold: 50, color: "#ff7043" },
      { threshold: 55, color: "#ffa726" },
      { threshold: 60, color: "#ffca28" },
      { threshold: 65, color: "#66bb6a" },
      { threshold: 100, color: "#26a69a" },
    ],
    // Red gradient (low=good, high=bad)
    risk: [
      { threshold: 50, color: "#26a69a" },
      { threshold: 55, color: "#66bb6a" },
      { threshold: 60, color: "#ffca28" },
      { threshold: 65, color: "#ffa726" },
      { threshold: 70, color: "#ef5350" },
      { threshold: 100, color: "#c62828" },
    ],
    // Green gradient for occupancy
    occupancy: [
      { threshold: 55, color: "#ef5350" },
      { threshold: 60, color: "#ff7043" },
      { threshold: 65, color: "#ffa726" },
      { threshold: 70, color: "#ffca28" },
      { threshold: 75, color: "#66bb6a" },
      { threshold: 100, color: "#26a69a" },
    ],
  };

  function getColor(value, scale) {
    for (const step of scale) {
      if (value <= step.threshold) return step.color;
    }
    return scale[scale.length - 1].color;
  }

  function getPortfolioColor(count) {
    if (count === 0) return "#22262f";
    if (count === 1) return "#2e7d32";
    if (count === 2) return "#43a047";
    if (count >= 3) return "#66bb6a";
    return "#22262f";
  }

  function init() {
    const paths = document.querySelectorAll(".ward-path");
    const tooltip = document.getElementById("map-tooltip");

    paths.forEach(path => {
      const ward = path.getAttribute("data-ward");

      path.addEventListener("mouseenter", (e) => {
        showTooltip(ward, e);
      });

      path.addEventListener("mousemove", (e) => {
        tooltip.style.left = (e.clientX + 12) + "px";
        tooltip.style.top = (e.clientY - 10) + "px";
      });

      path.addEventListener("mouseleave", () => {
        tooltip.style.display = "none";
      });

      path.addEventListener("click", () => {
        selectWard(ward);
      });
    });

    // Map mode selector
    document.getElementById("map-mode").addEventListener("change", (e) => {
      currentMode = e.target.value;
      updateColors();
      updateLegend();
    });

    updateColors();
    updateLegend();
  }

  function showTooltip(ward, e) {
    const tooltip = document.getElementById("map-tooltip");
    const wd = GameData.getWard(ward);
    if (!wd) return;

    const state = GameState.get();
    const props = state ? GameState.getPropertiesInWard(ward) : [];

    let metricHtml = "";
    switch (currentMode) {
      case "attractiveness":
        metricHtml = `<div class="tt-stat">Attractiveness: <span>${wd.attractiveness.toFixed(1)}</span></div>`;
        break;
      case "risk":
        metricHtml = `<div class="tt-stat">Risk: <span>${wd.riskScore.toFixed(1)}</span> (${wd.topRiskFactor})</div>`;
        break;
      case "occupancy":
        const occ = Engine.getEffectiveOccupancy(ward);
        metricHtml = `<div class="tt-stat">Occupancy: <span>${occ}%</span></div>`;
        break;
      case "portfolio":
        metricHtml = `<div class="tt-stat">Your properties: <span>${props.length}</span></div>`;
        break;
    }

    tooltip.innerHTML = `
      <div class="tt-ward">${wd.nameEn} (${ward})</div>
      ${metricHtml}
      <div class="tt-stat">ADR: <span>&#165;${Engine.getEffectiveADR(ward).toLocaleString()}</span></div>
      <div class="tt-stat">Facilities: <span>${wd.totalFacilities}</span></div>
    `;

    tooltip.style.display = "block";
    tooltip.style.left = (e.clientX + 12) + "px";
    tooltip.style.top = (e.clientY - 10) + "px";
  }

  function selectWard(ward) {
    // Deselect previous
    document.querySelectorAll(".ward-path.selected").forEach(p => p.classList.remove("selected"));

    // Select new
    const path = document.querySelector(`.ward-path[data-ward="${ward}"]`);
    if (path) path.classList.add("selected");

    selectedWard = ward;

    // Notify UI
    if (typeof UI !== "undefined") {
      UI.showWardDetail(ward);
    }
  }

  function getSelectedWard() {
    return selectedWard;
  }

  function updateColors() {
    const paths = document.querySelectorAll(".ward-path");
    const state = GameState.get();

    paths.forEach(path => {
      const ward = path.getAttribute("data-ward");
      const wd = GameData.getWard(ward);
      if (!wd) return;

      let color;
      switch (currentMode) {
        case "attractiveness":
          const attr = wd.attractiveness + (state?.wardDynamics?.[ward]?.attractivenessBonus || 0);
          color = getColor(attr, COLOR_SCALES.attractiveness);
          break;
        case "risk":
          color = getColor(wd.riskScore, COLOR_SCALES.risk);
          break;
        case "occupancy":
          const occ = Engine.getEffectiveOccupancy(ward);
          color = getColor(occ, COLOR_SCALES.occupancy);
          break;
        case "portfolio":
          const count = state ? GameState.getPropertiesInWard(ward).length : 0;
          color = getPortfolioColor(count);
          break;
      }

      path.style.fill = color;
    });
  }

  function updateLegend() {
    const legend = document.getElementById("map-legend");
    const scales = COLOR_SCALES[currentMode];

    if (currentMode === "portfolio") {
      legend.innerHTML = `
        <span class="legend-item"><span class="legend-swatch" style="background:#22262f"></span> None</span>
        <span class="legend-item"><span class="legend-swatch" style="background:#2e7d32"></span> 1</span>
        <span class="legend-item"><span class="legend-swatch" style="background:#43a047"></span> 2</span>
        <span class="legend-item"><span class="legend-swatch" style="background:#66bb6a"></span> 3+</span>
      `;
      return;
    }

    if (!scales) { legend.innerHTML = ""; return; }

    let html = "";
    const labels = {
      attractiveness: ["Low", "", "", "", "", "High"],
      risk: ["Low", "", "", "", "", "High"],
      occupancy: ["Low", "", "", "", "", "High"],
    };
    const lbls = labels[currentMode] || [];

    scales.forEach((step, i) => {
      const lbl = lbls[i] || "";
      html += `<span class="legend-item"><span class="legend-swatch" style="background:${step.color}"></span>${lbl}</span>`;
    });

    legend.innerHTML = html;
  }

  return { init, selectWard, getSelectedWard, updateColors, updateLegend };
})();
