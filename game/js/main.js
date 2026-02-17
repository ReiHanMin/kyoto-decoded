/* ===== Main Entry Point =====
   Initialize game, wire event handlers, game loop. */

(async function main() {
  console.log("[KyotoTycoon] Initializing...");

  // 1. Load pipeline data
  await GameData.load();

  // 2. Create or load game state
  if (GameState.hasSave()) {
    GameState.load();
    UI.toast("Game loaded from save", "info");
  } else {
    GameState.createNew();
  }

  // 3. Initialize map
  GameMap.init();

  // 4. Initial render
  UI.updateStatusBar();

  // 5. Wire up action buttons

  // Advance Quarter
  document.getElementById("btn-advance").addEventListener("click", () => {
    const state = GameState.get();
    if (state.gameOver) {
      UI.showGameOver(state.gameOverReason);
      return;
    }

    const report = Engine.advanceQuarter();
    if (!report) return;

    UI.updateStatusBar();
    GameMap.updateColors();

    // Refresh ward detail if one is selected
    const selectedWard = GameMap.getSelectedWard();
    if (selectedWard) {
      UI.showWardDetail(selectedWard);
    }

    // Show quarter report
    UI.showQuarterReport(report);

    // Check game over
    const postState = GameState.get();
    if (postState.gameOver) {
      // Close report first, then show game over after a beat
      setTimeout(() => {
        UI.showGameOver(postState.gameOverReason);
      }, 500);
    }

    // Auto-save
    GameState.save();
  });

  // Debt management
  document.getElementById("btn-debt").addEventListener("click", () => {
    UI.showDebtModal();
  });

  // Save
  document.getElementById("btn-save").addEventListener("click", () => {
    if (GameState.save()) {
      UI.toast("Game saved", "success");
    } else {
      UI.toast("Failed to save game", "error");
    }
  });

  // Load
  document.getElementById("btn-load").addEventListener("click", () => {
    if (!GameState.hasSave()) {
      UI.toast("No save found", "warning");
      return;
    }
    if (GameState.load()) {
      UI.updateStatusBar();
      GameMap.updateColors();
      const selectedWard = GameMap.getSelectedWard();
      if (selectedWard) UI.showWardDetail(selectedWard);
      UI.toast("Game loaded", "success");
    } else {
      UI.toast("Failed to load save", "error");
    }
  });

  // New Game
  document.getElementById("btn-new").addEventListener("click", () => {
    UI.openModal("New Game", `
      <p>Are you sure you want to start a new game? Current progress will be lost.</p>
    `, `
      <button class="btn btn-danger" id="btn-confirm-new">Start New Game</button>
      <button class="btn" id="btn-cancel-new">Cancel</button>
    `);

    document.getElementById("btn-confirm-new").onclick = () => {
      GameState.deleteSave();
      GameState.createNew();
      UI.updateStatusBar();
      GameMap.updateColors();
      document.getElementById("context-placeholder").style.display = "flex";
      document.getElementById("ward-detail").style.display = "none";
      UI.closeModal();
      UI.toast("New game started", "success");
    };

    document.getElementById("btn-cancel-new").onclick = () => UI.closeModal();
  });

  // Modal close button
  document.getElementById("modal-close").addEventListener("click", UI.closeModal);

  // Click overlay to close modal
  document.getElementById("modal-overlay").addEventListener("click", (e) => {
    if (e.target === document.getElementById("modal-overlay")) {
      UI.closeModal();
    }
  });

  // Keyboard shortcuts
  document.addEventListener("keydown", (e) => {
    // Don't capture when typing in inputs
    if (e.target.tagName === "INPUT" || e.target.tagName === "TEXTAREA") return;

    switch (e.key.toLowerCase()) {
      case "n":
        document.getElementById("btn-advance").click();
        break;
      case "s":
        if (e.ctrlKey) {
          e.preventDefault();
          document.getElementById("btn-save").click();
        }
        break;
      case "d":
        document.getElementById("btn-debt").click();
        break;
      case "escape":
        UI.closeModal();
        break;
      case "1":
        document.getElementById("map-mode").value = "portfolio";
        document.getElementById("map-mode").dispatchEvent(new Event("change"));
        break;
      case "2":
        document.getElementById("map-mode").value = "attractiveness";
        document.getElementById("map-mode").dispatchEvent(new Event("change"));
        break;
      case "3":
        document.getElementById("map-mode").value = "risk";
        document.getElementById("map-mode").dispatchEvent(new Event("change"));
        break;
      case "4":
        document.getElementById("map-mode").value = "occupancy";
        document.getElementById("map-mode").dispatchEvent(new Event("change"));
        break;
    }
  });

  // 6. Generate cherry blossom petals
  generatePetals();

  console.log("[KyotoTycoon] Ready! Select a ward to begin investing.");
})();

/**
 * Generate animated cherry blossom petals that float over the map.
 */
function generatePetals() {
  const container = document.getElementById("petals-container");
  if (!container) return;

  const PETAL_COUNT = 25;

  for (let i = 0; i < PETAL_COUNT; i++) {
    const petal = document.createElement("div");
    petal.className = "petal";

    // Random horizontal position
    petal.style.left = (Math.random() * 100) + "%";

    // Random size variation
    const scale = 0.6 + Math.random() * 0.8;
    petal.style.width = (8 * scale) + "px";
    petal.style.height = (10 * scale) + "px";

    // Random animation timing
    const duration = 8 + Math.random() * 10;  // 8-18 seconds
    const delay = Math.random() * 15;          // 0-15 second offset
    petal.style.animationDuration = duration + "s";
    petal.style.animationDelay = delay + "s";

    container.appendChild(petal);
  }
}
