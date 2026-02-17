# Kyoto Decoded: Analytical Framework & Methodology

## 1. Conceptual Framing

This project sits at the intersection of **tourism urbanism**, **heritage preservation regulation**, and **platform-driven land use change**. Kyoto's scenic district (景観地区) system represents one of Japan's most extensive attempts to regulate the visual and spatial character of a historic city. Simultaneously, the 2018 Housing Accommodation Business Act (住宅宿泊事業法) created a legal channel for short-term rentals that interacts with — but does not override — existing spatial regulations.

The central tension: scenic districts are designed to preserve neighborhood character, but the same qualities that make them preservation-worthy (historic streetscapes, temple proximity, traditional architecture) also make them commercially attractive for tourist accommodation. Minpaku operators face a regulatory landscape where **zoning determines what you can do** and **scenic designation shapes what it looks like** — but neither regime was designed with platform-era short-term rentals in mind.

This analysis treats the minpaku registry as a revealed-preference dataset: where operators choose to register tells us how they navigate this regulatory geography. The spatial and temporal patterns that emerge illuminate whether preservation and tourism are converging on or diverging from the same urban fabric.

## 2. Research Questions

**Primary:** Where are short-term rental (minpaku) registrations concentrating relative to Kyoto's scenic preservation and zoning regulations, and how is this spatial pattern changing over time?

**Extended (v0.5+):** How do all three accommodation categories (hotel permits, minpaku, OSM hotels) interact spatially, and what does cross-source validation reveal about regulatory gaps?

**Financial (v1.0):** Where in Kyoto does accommodation revenue performance meet land cost and regulatory reality, and how will the 2026 tax revision reshape investment attractiveness?

Sub-questions:
- What share of minpaku operate within designated scenic/landscape districts?
- Is new registration growth shifting toward or away from regulated zones?
- How does multi-unit stacking (multiple registrations at a single building) relate to spatial positioning?
- Do these patterns align with known policy interventions?
- Which facilities exist in one dataset but not another, and what does that gap reveal?
- How do demand seasonality and supply pressure interact at the ward level?
- What is the revenue-to-land-cost efficiency across wards, and how does it correlate with regulatory intensity?

## 3. Data Sources

### 3.1 Minpaku Registration Data
| Attribute | Detail |
|-----------|--------|
| Source | Kyoto City, Housing Accommodation Business Act (住宅宿泊事業法) registry |
| File | `届出住宅一覧` (Registered Lodging List), published 2026-01-31 |
| Records | 1,116 active registrations |
| Fields | Registration ID (届出番号), address (届出住宅の所在地), registration date (届出年月日) |
| Coverage | All registered minpaku in Kyoto City |
| Date range | 2018-06-15 to 2026-01-30 |
| Limitations | Active registrations only; does not capture cancellations, suspensions, or unregistered operators |

### 3.2 Scenic/Landscape District Data (景観地区)
| Attribute | Detail |
|-----------|--------|
| Source | Ministry of Land, Infrastructure, Transport and Tourism (MLIT), National Land Numerical Information (国土数値情報) |
| Dataset | A35b: Landscape Districts & Quasi-Landscape Districts (景観地区・準景観地区) |
| Year | 2014 |
| Format | Shapefile (converted to GeoJSON) |
| Polygons | 36 features covering 8 district types |
| CRS | JGD2000 geographic (EPSG:4612), reprojected to WGS84 (EPSG:4326) |
| Limitations | 2014 vintage; boundaries may have been amended since publication |

#### District types in dataset:
- 山ろく型美観地区 (Mountain-base aesthetic)
- 山並み背景型美観地区 (Mountain-backdrop aesthetic)
- 岸辺型美観地区 (Waterfront aesthetic)
- 旧市街地型美観地区 (Old town aesthetic)
- 歴史遺産型美観地区 (Historical heritage aesthetic)
- 沿道型美観地区 (Roadside aesthetic)
- 市街地型美観形成地区 (Urban aesthetic formation)
- 沿道型美観形成地区 (Roadside aesthetic formation)

### 3.3 Zoning Data (用途地域)
| Attribute | Detail |
|-----------|--------|
| Source | MLIT, National Land Numerical Information (国土数値情報) |
| Dataset | A29: Land Use Zones (用途地域), Kyoto City (code 26100) |
| Year | 2019 |
| Format | GeoJSON |
| Polygons | 1,167 features covering 10 zone types (of 12 possible) |
| Properties | Zone code, zone name, building coverage ratio (建蔽率), floor area ratio (容積率) |
| Limitations | 2019 vintage; does not capture subsequent zoning amendments |

### 3.4 Hotel/Ryokan Data
| Attribute | Detail |
|-----------|--------|
| Source | OpenStreetMap via Overpass API |
| Query date | 2026-02 |
| Records | 700 features (493 hotels, 136 ryokan/guesthouse, 71 hostels) |
| Fields | Name, name_en, type, rooms, stars, address, phone, website, OSM ID |
| Coverage | Crowdsourced; strong in central Kyoto, weaker in peripheral wards |
| Data completeness | Name: 90%, English name: 35%, Room count: 10%, Star rating: 5% |
| License | Open Database License (ODbL) |
| Limitations | No temporal data (opening/closing dates); crowdsourced coverage may undercount smaller establishments; classification between guest_house and ryokan is subjective |

**Why Overpass API over alternatives:**
- MLIT A30 dataset (宿泊容量メッシュデータ) was downloaded but file was corrupted
- Overpass provides individual facility locations with coordinates (no geocoding needed)
- Free, no API key, permissive license for research use

### 3.5 Hotel Business Act Permit Data (旅館業法)
| Attribute | Detail |
|-----------|--------|
| Source | Kyoto City Open Data Portal, Dataset 00039 |
| File | 旅館業法に基づく許可施設一覧, January 2026 snapshot |
| Publisher | Kyoto City Health and Welfare Bureau (保健福祉局) |
| Records | 3,739 geocoded (of 3,752 parsed; 13 out-of-bounds rejected) |
| Types | 旅館・ホテル: 635 (17%), 簡易宿所: 3,104 (83%) |
| Excluded | 施設外玄関帳場 (off-site front desks, ~132 entries) |
| Fields | Name, ward, address, operator, type, permit date |
| Date range | 1936–2026 (cumulative list of all currently valid permits) |
| Geocoded with | jageocoder v2.2.0 (99.7% success rate; 74.8% lot-level) |
| License | CC-BY 4.0 |
| Limitations | Active permits only; revoked/expired permits not visible; cumulative snapshot not differential; no room counts or capacity data |

**Why this dataset matters:**
- Provides the temporal dimension that OSM hotel data completely lacks
- Reveals the 簡易宿所 (simple lodging) category — 3,104 facilities in a regulatory tier between traditional hotels and minpaku
- Official government registry: complete census of permitted facilities vs crowdsourced OSM sample
- Monthly snapshots available (118 files, Nov 2016–Feb 2026); future work could diff snapshots to detect closures

## 4. Methodology

### 4.1 Address Geocoding

Addresses were geocoded using **jageocoder v2.2.0**, an offline Python geocoder built on the University of Tokyo CSIS Address Matching Service data.

| Parameter | Value |
|-----------|-------|
| Dictionary | `jukyo_all_20250423_v22` (full residential address database) |
| Resolution | 街区・地番 level (block/lot number, level 7) |
| Success rate | 1,116 / 1,116 (100%) |
| Coordinate system | WGS84 (EPSG:4326) |

**Why jageocoder over alternatives:**
- Nominatim (OpenStreetMap) resolved only to neighborhood (町) level for Japanese addresses with lot numbers (番地)
- jageocoder resolves to lot/block level using the national residential address registry
- Offline execution eliminates API rate limits and enables reproducibility

**Limitation:** Geocoding resolves to the lot parcel centroid, not the exact building footprint. Multiple units at the same lot number share identical coordinates.

### 4.2 Tourism Statistics Integration (v0.9+)

Published tourism data anchors the demand-side model:

| Source | Data | Granularity | Years |
|--------|------|-------------|-------|
| Kyoto City Tourism Association (kyokanko.or.jp) | Annual visitor counts | City-wide | 2017–2025 |
| JNTO | International arrival statistics | National, monthly | 2017–2025 |
| MLIT 宿泊旅行統計調査 | Occupancy rates, ADR, RevPAR | Prefecture/city | 2019–2024 |
| Kyoto Prefecture tourism statistics | Seasonal patterns | City-wide, monthly | 2019–2025 |
| National Land Agency (国土交通省) | 公示地価 (official land prices) | Per ward | 2025 |
| Kyoto City Ordinance | Accommodation tax schedules | City-wide | Current + 2026 revision |

**ADR/RevPAR data (city-wide, from Kyoto Tourism Association 2024 report):**
- ADR: ¥15,610 (2019) → ¥17,403 (2023) → ¥20,195 (2024, record high)
- RevPAR: ¥12,691 (2019) → ¥12,774 (2023) → ¥15,853 (2024)
- Occupancy: 80.6% (2019) → 73.4% (2023) → 78.5% (2024)

**Ward land prices (¥/m², 2025 公示地価):**
Range from ¥160,346 (Yamashina) to ¥2,454,928 (Shimogyo). Central tourist wards (Shimogyo, Nakagyo, Higashiyama) show 8–10% YoY increases; peripheral wards show 3% increases.

**Accommodation tax schedules:**
- Current (until Feb 2026): ¥200 (<¥20k), ¥500 (¥20k–¥50k), ¥1,000 (≥¥50k)
- Revised (from Mar 2026): ¥200 (<¥6k), ¥400 (¥6k–¥20k), ¥1,000 (¥20k–¥50k), ¥4,000 (¥50k–¥100k), ¥10,000 (≥¥100k)

### 4.3 Spatial Analysis

#### Point-in-polygon classification
Each minpaku point was classified by:
1. **Scenic district membership**: `geopandas.sjoin(predicate='within')` against the landscape district polygons
2. **Zoning classification**: `geopandas.sjoin(predicate='within')` against zoning polygons

Zone classes were grouped as:
- **Residential**: Zones 1-6 (第一種低層住居専用 through 第二種住居)
- **Commercial**: Zones 8-9 (近隣商業, 商業)
- **Industrial**: Zones 10-12 (準工業, 工業, 工業専用)
- **Quasi-residential**: Zone 7 (準住居)

#### Building deduplication
Registrations sharing identical coordinates were grouped into "buildings":
- 1,116 registrations → 592 unique buildings
- 464 single-unit buildings, 96 with 2-5 units, 29 with 6-20, 3 with 20+
- Maximum stacking: 44 units at one Higashiyama location

#### Boundary distance analysis
- All geometries reprojected to JGD2011 / Japan Plane Rectangular CS VI (EPSG:6674) for meter-accurate distance calculation
- Scenic polygon boundaries extracted via `shapely.boundary`
- Per-building distance to nearest scenic boundary computed via `shapely.distance()`
- Thresholds: 50m, 100m, 200m, 500m, 1000m

### 4.4 Temporal Analysis

Registrations segmented into periods aligned with known policy/external events:
| Period | Event |
|--------|-------|
| 2018 | Minpaku law enacted (June 15); initial registration wave |
| 2019 | Kyoto City 180-day operating cap and restricted zone designations in effect |
| 2020-2022 | COVID-19 pandemic; international border closure; state of emergency declarations |
| 2023-present | Tourism recovery; record inbound visitor numbers |

### 4.5 Strategic Signals (v0.5+)

Ward-level composite signals computed from enriched datasets (`compute_signals.py`):
- **Saturation**: Facility count by type per ward (hotel/ryokan, simple lodging, minpaku, OSM hotels)
- **Friction**: Share of facilities in residential + scenic zones (proxy for community impact)
- **Growth momentum**: Ratio of recent permits (2023+) to pre-pandemic permits (2018–2019)
- **簡易宿所 dominance**: Simple lodging share of total permits (city-wide: 83%)
- **Stacking intensity**: Average units per building, buildings with 3+ units
- **Composite score**: Weighted combination producing ward alert levels (high/moderate/low)

### 4.6 Risk Scoring (v0.6)

Per-facility risk scores computed via `compute_risk_scores.py`:
- Unified GeoDataFrame of all 5,555 facilities (permits + minpaku + OSM hotels)
- 7 risk factors: scenic zone (20%), residential zone (15%), stacking (15%), competition density (15%), growth area (10%), permit age (10%), boundary proximity (15%)
- Weighted composite 0–100 score, classified as low (<30), moderate (30–60), high (>60)
- Ward-level aggregation: mean risk, high-risk share

### 4.7 Spatial Interaction Model (v0.6)

Gravity-inspired pull/push/tension model (`compute_spatial_interaction.py`):
- **Pull**: Tourism attraction drawing accommodation toward heritage/transit nodes
- **Push**: Regulatory and community resistance displacing accommodation
- **Tension**: Product of pull × push — high values indicate contested locations
- Positions classified as: sweet_spot (high pull, low push), contested (high both), fringe (low both)
- Computed for all 5,555 facilities via distance-weighted interaction with tourism POIs and regulatory zones

### 4.8 Scenario Simulation (v0.7)

Four policy scenarios projecting 2027–2031 growth (`simulate_scenarios.py`):
- **A. Baseline**: Current growth trajectory continues
- **B. Scenic restriction**: Zero new permits in scenic + residential friction zones
- **C. Stacking cap**: Maximum 3 minpaku units per building enforced
- **D. Tourism corridor**: 20% growth boost in station-adjacent wards (Shimogyo, Nakagyo, Fushimi, Minami)
- Per-ward annual projections based on recent-period growth rates
- Friction zone impact estimated per scenario

### 4.9 Cross-Source Validation (v0.8)

Three-way facility matching across datasets with no shared identifiers (`cross_validate.py`):
- **Permit ↔ OSM**: Spatial (100m buffer) + name similarity (SequenceMatcher) + zone agreement
- **Permit ↔ Minpaku**: Spatial + address component matching
- **OSM ↔ Minpaku**: Spatial only
- Confidence scoring (0–1), greedy best-match assignment
- 6 discrepancy categories: unmatched_osm, unmatched_permit, type_mismatch, regulatory_lag, minpaku_cluster, duplicate
- Ward assignment for OSM hotels via point-in-polygon join against ward boundaries

### 4.10 Demand-Supply Model (v0.9)

Three-layer model combining demand and supply signals (`build_demand_model.py`):

**Layer 1: Monthly demand index** (per ward, 36 months):
- Published visitor counts × seasonality × ward demand weight × occupancy × international share
- Ward demand weights derived from attraction density and accommodation concentration (Shimogyo 22%, Higashiyama 18%, Nakagyo 16%)

**Layer 2: Supply pressure index** (per ward, 8 components):
- Saturation (20%), growth momentum (15%), scenic friction (15%), high-risk share (15%), competition (10%), regulatory gap (10%), stacking (8%), tension (7%)

**Layer 3: Composite risk-opportunity** (per ward):
- Regulatory tightening probability: f(supply pressure, friction, risk, regulatory gaps) × 1.5 amplifier
- Development hotspot probability: f(demand, growth, sweet spots) × regulatory damping
- Strategic classifications: saturated_hotspot, contested_growth, growth_opportunity, oversaturated, balanced, peripheral

### 4.11 Revenue Intelligence Model (v1.0)

Grounded financial performance layer (`build_revpar_model.py`):

**Ward ADR estimation** — no per-ward ADR is published, so ward-level ADR is derived from three observable proxies anchored to the published city-wide ADR (¥20,195):
1. Accommodation type mix (40% weight) — hotel/ryokan ratio from strategic signals
2. Tourism demand weight (35% weight) — from demand model
3. Land price tier (25% weight) — 公示地価 per ward

Ward ADR modifier range: 0.6× to 1.4× of city ADR. Result: ¥15,752 (Kita) to ¥25,547 (Shimogyo).

**Monthly RevPAR** = ward ADR × year ratio × seasonal pricing factor × monthly occupancy. Seasonal pricing derived from occupancy-ADR correlation in MLIT data (peak months Apr/Nov: ~1.18×, trough months Feb/Jun: ~0.88×).

**Accommodation tax impact**: Per-ward tax burden under both current and 2026 schedules. City-wide tax revenue estimated to double from ¥543M to ¥1.09B under the 2026 revision.

**Investment attractiveness score** (0–100, 5 components):
- RevPAR performance (25%) — ward RevPAR normalized to max
- Revenue-to-land ratio (25%) — annual RevPAR per ¥M land cost
- Supply headroom (20%) — inverse of saturation
- Regulatory stability (15%) — inverse of regulatory tightening probability
- Growth momentum (15%) — growth ratio from signals

**Important caveat**: Ward ADR estimates are derived, not directly measured. The model is transparent about this: modifiers are documented, the city-wide anchor is published data, and no fabricated per-facility financial data is presented.

## 5. Key Findings

### Finding 1: Scenic zone concentration is rising
- 2018: 58% of new registrations in scenic zones
- 2023-present: 75% of new registrations in scenic zones
- Signal holds across multiple wards (4 rising, 2 falling), not driven by a single outlier
- Three central wards (Shimogyo, Nakagyo, Kamigyo) are 100% scenic by design

### Finding 2: Commercial-scenic strategy dominates post-recovery growth
- Commercial zone share: 37% (2018) → 49% (2023+)
- 93% of commercial-zone minpaku also sit inside scenic districts
- Interpretation: operators select commercially-zoned parcels inside scenic areas to combine regulatory permissiveness with tourist-attractive locations

### Finding 3: Residential-in-scenic pressure is returning to launch levels
- Dropped from 20.5% (2018) to 8.5% (2020, COVID)
- Recovered to 22-24% (2024-2026) at both unit and building level
- This metric proxies for community friction potential

### Finding 4: Stacking is a significant growth mechanism
- 47% of all registrations are at buildings with multiple units
- Stacking intensity is highest near scenic boundaries (2.5 units/building within 100m) vs. interior (1.8) or far outside (1.6)
- 2024 residential-in-scenic growth was primarily unit stacking, not new building entry; 2025 shows new building entry resuming

### Finding 5: Timeline aligns with external events
- Registration volumes track policy shocks (law enactment, COVID, recovery) with high fidelity
- No anomalous periods that would suggest data quality issues

### Finding 6: Shimogyo is the only saturated hotspot (v0.9)
- Demand-supply model classifies Shimogyo as the sole "saturated hotspot" (high demand index 0.69, high supply pressure 0.53)
- 6 of 11 wards are "balanced," 2 are "contested growth" (high demand but regulatory headwinds), 2 are "growth opportunity"
- City-wide mean regulatory tightening probability is 49.2% — regulation is a coin-flip across wards, not a certainty

### Finding 7: Cross-validation reveals 87 unmatched OSM hotels (v0.8)
- Of 700 OSM-mapped hotels, 474 confidently match a permit, 139 are tentative matches, and 87 have no corresponding permit within 100m
- 1,471 permits have no OSM or minpaku presence — largely pre-2000 permits for facilities that may have closed
- 853 minpaku cluster near permits (3+ within 100m), concentrated in Shimogyo and Nakagyo
- Match rate highest in dense central wards (Shimogyo 46.7%), lowest in peripheral wards

### Finding 8: Revenue performance inversely correlates with investment attractiveness (v1.0)
- Shimogyo has the highest RevPAR (¥25,201 peak month) but only moderate attractiveness (41.9/100) due to market saturation and regulatory risk
- Fushimi (72.6) and Yamashina (72.1) score highest on attractiveness — lower revenue but dramatically better revenue-to-land ratios and supply headroom
- Higashiyama is "Challenging" (39.4) despite strong revenue — it is the most regulated and saturated ward after Shimogyo
- The revenue-to-land ratio spans 10x (Shimogyo 10.5 vs Yamashina 100.0), making peripheral wards structurally more efficient

### Finding 9: The 2026 accommodation tax revision doubles operator burden (v1.0)
- City-wide tax revenue estimated at ¥543M (current) to ¥1.09B (2026 revision)
- For a ward-average ADR of ¥20k, tax rises from ¥200 to ¥400 (100% increase)
- High-ADR wards (Shimogyo at ¥25.5k) see tax jump from ¥500 to ¥1,000
- The new 5-tier schedule with a ¥10,000 ceiling for luxury properties (≥¥100k/night) is unprecedented among Japanese cities

### Finding 10: Kyoto's ADR growth outpaces pre-pandemic levels (v1.0)
- ADR surged 16% YoY from ¥17,403 (2023) to ¥20,195 (2024) — 29.4% above 2019's ¥15,610
- RevPAR recovered to ¥15,853 (2024), 24.9% above 2019 levels, driven by ADR growth more than occupancy recovery
- Occupancy at 78.5% still trails the 2019 peak of 80.6%, suggesting the market is price-led rather than volume-led
- International visitors now account for 56.8% of guest-nights in peak months (Dec 2024), with China at 24.5% — a structural shift in the demand mix

## 6. Robustness Checks

| Test | Method | Result |
|------|--------|--------|
| Ward normalization | Scenic share by ward across periods | Rising in 4/6 testable wards; not single-ward driven |
| Building deduplication | Recompute all metrics at unique-coordinate level | All three signals hold; residential-in-scenic signal sharpens |
| Policy shock alignment | Overlay registration counts with known events | Perfect alignment; credible temporal pattern |
| Boundary edge effect | Distance-to-boundary analysis | 23% within 100m; higher stacking at edges; story is primarily interior, not boundary gaming |

## 7. Why This Matters

### Heritage preservation under tourism pressure
Kyoto's scenic districts exist to protect the visual coherence of historically significant areas — temple surroundings, traditional machiya streetscapes, mountain-base viewsheds. The finding that 75% of post-recovery minpaku registrations fall inside these zones means the accommodation sector is concentrating precisely where the preservation regime is most active. This is not inherently problematic — commercial zones within scenic districts are designed to accommodate economic activity — but the trajectory demands monitoring.

### The commercial-scenic arbitrage
The dominant operator strategy revealed by this data — selecting commercially-zoned parcels inside scenic districts — represents a rational response to Kyoto's layered regulatory landscape. Commercial zoning permits higher-intensity use and longer operating periods, while scenic district location provides the tourist-attracting proximity to heritage sites. Whether this arbitrage undermines the intent of either regulatory layer is a policy question this data can inform but not answer.

### Residential friction as an early warning
The residential-in-scenic metric (now back to 22-24%, matching 2018 launch levels) is the most policy-relevant signal. Residential zones have the strictest operating caps and the highest potential for neighbor complaints. The return to launch-era levels after a COVID-era dip suggests that the structural incentives driving residential minpaku entry have not been altered by existing regulations — only temporarily suppressed by an external demand shock.

### Stacking as invisible intensification
From a street-level perspective, a single building with 44 registered units looks the same as one with a single registration. But the impact on neighborhood character, noise, waste management, and shared infrastructure is dramatically different. The finding that stacking concentrates near scenic boundaries and in commercially-zoned scenic areas suggests that intensification is happening in ways that building-count statistics alone would not capture.

### The revenue-attractiveness inversion (v1.0)
The finding that investment attractiveness is highest in peripheral wards (Fushimi 72.6, Yamashina 72.1) and lowest in the premium tourist core (Higashiyama 39.4) has practical implications. It suggests that Kyoto's accommodation market is approaching a structural tipping point in its central wards — where the combination of land cost (¥2.45M/m² in Shimogyo), regulatory pressure (49% regulatory tightening probability), and market saturation makes new entry economically questionable, even as revenue per room reaches record levels. The 2026 tax revision amplifies this dynamic by doubling the per-night tax burden.

### Tax policy as a spatial instrument (v1.0)
The accommodation tax revision — from 3 tiers to 5, with a 50× ceiling increase (¥200 to ¥10,000) — is not just a revenue measure. By disproportionately burdening high-ADR properties concentrated in central wards, it functions as a de facto spatial pricing instrument that could accelerate the revenue-attractiveness inversion already visible in the data. Whether this is intentional policy design or an incidental outcome of revenue maximization is a question worth asking.

## 8. Limitations & Caveats

### Data limitations
1. **Survivorship bias**: Dataset contains only currently active registrations. Cancelled or suspended listings are invisible. The true historical registration rate was higher than shown. Trend analysis understates early-period activity more than recent activity, potentially exaggerating the appearance of growth.
2. **No illegal operator data**: Unregistered minpaku operations are not captured. If illegal operators concentrate differently from registered ones (e.g., avoiding scenic districts to escape inspection), the true spatial distribution could differ substantially from the registered subset.
3. **Limited demand-side data**: City-wide ADR, RevPAR, and occupancy are published, but per-ward and per-facility financial data is not available. Ward-level ADR estimates are derived from observable proxies, not directly measured. Registration counts proxy for supply at the facility level.

### Spatial data limitations
4. **Scenic district vintage**: Landscape district boundaries are from 2014. Any boundary amendments after this date are not reflected. Kyoto has periodically expanded scenic designations, so some points classified as "outside" may now be inside current boundaries.
5. **Zoning vintage**: Zoning data is from 2019. Post-2019 zoning changes are not captured. This is less concerning than scenic vintage since zoning amendments are infrequent.
6. **Geocoding precision**: Lot-level geocoding places points at parcel centroids, not exact building footprints. Actual positions may differ by 10-50m. This affects boundary distance calculations at fine resolution (the 50m threshold is near the precision limit) but does not materially affect point-in-polygon classification for large scenic polygons.

### Methodological limitations
7. **Building deduplication assumes coordinate identity**: Buildings are grouped by exact coordinate match. Two genuinely separate buildings at adjacent lots could share a geocoded coordinate if they resolve to the same lot number. Conversely, a large complex spanning multiple lot numbers could appear as separate buildings.
8. **Correlation, not causation**: Spatial co-occurrence of minpaku with scenic districts does not prove that operators choose locations *because* of scenic designation. Other correlated factors (transit access, property prices, tourism infrastructure) may drive the same pattern.
9. **Ecological fallacy risk**: Ward-level and zone-level aggregations mask internal variation. A ward with 70% scenic share overall may have micro-clusters that behave differently from the aggregate.
10. **Single-city scope**: Findings are specific to Kyoto's regulatory geography and may not generalize to other Japanese cities with different scenic/zoning configurations.

### Revenue model limitations (v1.0)
11. **Ward ADR is estimated, not measured**: No per-ward ADR data is published. The 3-proxy derivation (type mix, demand weight, land price) is plausible but unverified. Actual ward ADR could differ significantly from estimates.
12. **No per-facility revenue data**: RevPAR calculations apply ward-level averages. Individual properties vary enormously — a luxury ryokan and a budget guesthouse in the same ward will have radically different ADR.
13. **Land price proxy**: 公示地価 reflects average land value per ward, not accommodation-specific land costs. Actual site acquisition costs depend on parcel size, location within the ward, and land use restrictions.
14. **Tax revenue estimates assume uniform occupancy**: Annual tax revenue calculations use the city-wide average occupancy rate (78.5%) applied uniformly across all wards and facility types. Actual tax collection depends on per-facility rate cards, which are not observed.
15. **Investment attractiveness is not investment advice**: The composite score reflects observable structural factors but omits construction costs, financing conditions, labor markets, management efficiency, and demand uncertainty. It indicates relative positioning, not absolute viability.

## 9. Reproducibility

### Environment
- Python 3.12, Windows 11
- Key packages: geopandas, jageocoder 2.2.0, pandas, shapely, numpy, requests, difflib
- jageocoder dictionary: `jukyo_all_20250423_v22` (residential address DB)
- Frontend: Leaflet.js 1.9.4, Leaflet.markercluster 1.5.3 (CDN, no build step)

### Analytical workflow

```
┌─────────────────────────────────────────────────────────────────────────┐
│  STAGE 1: DATA ACQUISITION                                            │
│                                                                         │
│  Kyoto City registry ──→ data/minpaku_50 - Sheet1.csv (1,116 rows)     │
│  MLIT A35b shapefiles ──→ data/keikan.geojson (36 polygons)            │
│  MLIT A29 GeoJSON ──→ data/youto_chiiki.geojson (1,167 polygons)       │
│  OSM Overpass API ──→ data/hotels.geojson (700 facilities)             │
│  Kyoto City Open Data ──→ data/hotel_permits_raw.xlsx (3,752 permits)  │
│  Overpass API ──→ data/tourism_pois.geojson (shrines, temples, etc.)   │
│  Overpass API ──→ data/ward_boundaries.geojson (11 ward polygons)      │
└──────────────────────────────┬─────────────────────────────────┬───┬────┘
                               │                                 │   │
             ┌─────────────────┘                                 │   │
             ▼                                                   │   │
┌──────────────────────────────────┐                             │   │
│  STAGE 2: GEOCODING              │                             │   │
│                                  │                             │   │
│  Minpaku: CSV → jageocoder       │                             │   │
│  Permits: Excel → parse → jgc    │                             │   │
│  Scripts: geocode_minpaku.py,    │                             │   │
│           parse_hotel_permits.py,│                             │   │
│           geocode_hotel_permits  │                             │   │
└──────────────┬───────────────────┘                             │   │
               │                                                 │   │
               ▼                                                 ▼   ▼
┌─────────────────────────────────────────────────────────────────────────┐
│  STAGE 3: SPATIAL ENRICHMENT (all point datasets)                      │
│                                                                         │
│  Points × Scenic polygons ──→ in_scenic, scenic_type (sjoin)           │
│  Points × Zoning polygons ──→ zone_code, zone_name, zone_class         │
│  Output: minpaku_enriched (1,116) + hotels_enriched (700)              │
│          + hotel_permits_enriched (3,739)                               │
│  Scripts: enrich_hotels.py, enrich_hotel_permits.py                    │
└──────────────┬──────────────────────────────────────────────────────────┘
               │
               ▼
┌──────────────────────────────────┐
│  STAGE 4: BUILDING AGGREGATION   │
│  1,116 units ──→ 592 buildings   │
│  Output: minpaku_buildings.json  │
└──────────────┬───────────────────┘
               │
               ▼
┌─────────────────────────────────────────────────────────────────────────┐
│  STAGE 5: FOUNDATIONAL ANALYSIS                                        │
│                                                                         │
│  compare_accommodation.py ──→ comparison_stats.json                    │
│  analyze_stacking.py ──→ stacking_analysis.json                        │
│  analyze_hotel_permits.py ──→ hotel_permit_stats.json                  │
└──────────────┬──────────────────────────────────────────────────────────┘
               │
               ▼
┌─────────────────────────────────────────────────────────────────────────┐
│  STAGE 6: STRATEGIC SIGNALS & RISK SCORING                             │
│                                                                         │
│  compute_signals.py ──→ strategic_signals.json (ward composites)       │
│  compute_risk_scores.py ──→ risk_scores.json + risk_scores.geojson     │
│  compute_spatial_interaction.py ──→ spatial_interaction.json            │
│  fetch_tourism_pois.py ──→ tourism_pois.geojson                        │
│  create_ward_boundaries.py ──→ ward_boundaries.geojson (11 wards)      │
└──────────────┬──────────────────────────────────────────────────────────┘
               │
               ▼
┌─────────────────────────────────────────────────────────────────────────┐
│  STAGE 7: CROSS-VALIDATION & MODELING                                  │
│                                                                         │
│  cross_validate.py ──→ cross_validation.json + .geojson                │
│  simulate_scenarios.py ──→ scenario_projections.json (4 scenarios)     │
│  build_demand_model.py ──→ demand_model.json (3-layer model)           │
│  build_revpar_model.py ──→ revpar_model.json (revenue intelligence)    │
└──────────────┬──────────────────────────────────────────────────────────┘
               │
               ▼
┌─────────────────────────────────────────────────────────────────────────┐
│  STAGE 8: INTERACTIVE VISUALIZATION                                    │
│                                                                         │
│  kyoto-decoded.html — single-file Leaflet.js application               │
│  15 data fetches, 6 accordion panels, ward choropleth, 8 map layers   │
│  Interactive charts: demand trend, RevPAR trend, scenario comparison   │
│  Ward-level drill-down for all metrics                                 │
└─────────────────────────────────────────────────────────────────────────┘
```

### File manifest

#### Source data
| File | Description |
|------|-------------|
| `data/minpaku_50 - Sheet1.csv` | Source registration data (1,116 records) |
| `data/hotel_permits_raw.xlsx` | Raw permit Excel from Kyoto City Open Data |
| `data/keikan.geojson` | Scenic/landscape district polygons (MLIT A35b, 2014) |
| `data/youto_chiiki.geojson` | Zoning district polygons (MLIT A29, 2019) |

#### Geocoded & enriched datasets
| File | Description |
|------|-------------|
| `data/minpaku.geojson` | Geocoded minpaku point features |
| `data/minpaku_enriched.geojson` | Unit-level with scenic/zoning flags (1,116) |
| `data/minpaku_buildings.geojson` | Building-level aggregation with stacking (592) |
| `data/hotels.geojson` | OSM hotel/ryokan/hostel features (700) |
| `data/hotels_enriched.geojson` | Hotels enriched with scenic/zoning flags |
| `data/hotel_permits.csv` | Parsed permit data (3,752 facilities) |
| `data/hotel_permits.geojson` | Geocoded permit points (3,739) |
| `data/hotel_permits_enriched.geojson` | Permits with scenic/zoning flags |
| `data/tourism_pois.geojson` | Tourism POIs from Overpass (shrines, temples, stations) |
| `data/ward_boundaries.geojson` | 11 Kyoto ward polygons from Overpass |

#### Analysis outputs
| File | Description |
|------|-------------|
| `data/comparison_stats.json` | Comparative analysis: hotels vs minpaku |
| `data/stacking_analysis.json` | Stacking/pseudo-hotel analysis |
| `data/hotel_permit_stats.json` | Permit temporal/spatial analysis |
| `data/strategic_signals.json` | Ward-level composite signals (saturation, friction, growth) |
| `data/risk_scores.json` | Ward-level risk aggregations |
| `data/risk_scores.geojson` | Per-facility risk scores (5,555 features) |
| `data/spatial_interaction.json` | Pull/push/tension model per ward |
| `data/cross_validation.json` | Cross-source match/discrepancy summary |
| `data/cross_validation.geojson` | Per-facility match status (5,555 features) |
| `data/scenario_projections.json` | 4-scenario projections (2027–2031) |
| `data/demand_model.json` | 3-layer demand-supply model (monthly, per ward) |
| `data/revpar_model.json` | RevPAR, tax impact, investment attractiveness |

#### Cache files
| File | Description |
|------|-------------|
| `data/geocode_cache.json` | Minpaku geocoding cache |
| `data/hotel_permits_geocode_cache.json` | Permit geocoding cache |

#### Scripts (19 total, in pipeline order)
| File | Description |
|------|-------------|
| `scripts/geocode_minpaku.py` | Minpaku address geocoding (jageocoder) |
| `scripts/fetch_hotels.py` | Hotel data acquisition from Overpass API |
| `scripts/enrich_hotels.py` | Hotel spatial enrichment (scenic/zoning sjoin) |
| `scripts/fetch_hotel_permits.py` | Permit data download from Kyoto City |
| `scripts/parse_hotel_permits.py` | Permit Excel parsing to CSV |
| `scripts/geocode_hotel_permits.py` | Permit address geocoding (jageocoder) |
| `scripts/enrich_hotel_permits.py` | Permit spatial enrichment |
| `scripts/compare_accommodation.py` | Comparative analysis (3-way overlap) |
| `scripts/analyze_stacking.py` | Stacking and pseudo-hotel analysis |
| `scripts/analyze_hotel_permits.py` | Permit temporal/spatial analysis |
| `scripts/compute_signals.py` | Ward-level strategic signals |
| `scripts/fetch_tourism_pois.py` | Tourism POI acquisition from Overpass |
| `scripts/compute_risk_scores.py` | Per-facility risk scoring |
| `scripts/compute_spatial_interaction.py` | Pull/push/tension gravity model |
| `scripts/create_ward_boundaries.py` | Ward boundary fetch from Overpass |
| `scripts/simulate_scenarios.py` | 4-scenario growth projections |
| `scripts/cross_validate.py` | Cross-source facility matching |
| `scripts/build_demand_model.py` | 3-layer demand-supply model |
| `scripts/build_revpar_model.py` | RevPAR & investment attractiveness model |

#### Visualization & documentation
| File | Description |
|------|-------------|
| `kyoto-decoded.html` | Interactive map (Leaflet.js, 15 data layers, 6 panels) |
| `METHODOLOGY.md` | This file — analytical framework & methodology |
| `HOTEL_COMPARISON.md` | Comparative analysis: hotels vs minpaku |

## 10. Citation

Data sources:
- Kyoto City. "住宅宿泊事業法に基づく届出住宅一覧." Published 2026-01-31.
- Kyoto City. "旅館業法に基づく許可施設一覧." Dataset 00039, January 2026 snapshot. CC-BY 4.0. https://data.city.kyoto.lg.jp/dataset/00039/
- Ministry of Land, Infrastructure, Transport and Tourism. "国土数値情報 用途地域データ (A29)." 2019.
- Ministry of Land, Infrastructure, Transport and Tourism. "国土数値情報 景観地区・準景観地区データ (A35b)." 2014.
- Ministry of Land, Infrastructure, Transport and Tourism. "宿泊旅行統計調査." Monthly/annual accommodation statistics.
- Kyoto City Tourism Association (公益社団法人 京都市観光協会). "データ月報." Monthly ADR, RevPAR, occupancy reports. https://www.kyokanko.or.jp/
- National Land Agency (国土交通省). "地価公示." Official land prices (公示地価), 2025.
- Kyoto City. "京都市宿泊税条例." Accommodation tax ordinance (current + 2026 revision). https://www.city.kyoto.lg.jp/gyozai/page/0000236942.html
- Japan National Tourism Organization (JNTO). International visitor arrival statistics.
- OpenStreetMap contributors. Hotel/ryokan/hostel data, tourism POIs, and ward boundaries via Overpass API. Queried 2026-02. Licensed under ODbL.
- jageocoder address dictionary based on Ministry of Justice registered address data and Geospatial Information Authority of Japan (GSI) data.
