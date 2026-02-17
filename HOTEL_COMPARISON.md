# Tourism Accommodation Spatial Dynamics in Kyoto

## Comparative Analysis: Hotels/Ryokan vs Minpaku

### 1. Dataset Overview

| Dataset | Source | Records | Coverage |
|---------|--------|---------|----------|
| Minpaku (units) | Kyoto City registry (2026-01-31) | 1,116 | Active registrations, 2018-2026 |
| Minpaku (buildings) | Deduplicated by coordinate | 592 | Unique locations |
| Hotels/Ryokan/Hostels | OpenStreetMap via Overpass API | 700 | Crowdsourced, current footprint |

**Hotel dataset breakdown:**
- Hotels: 493 (70%)
- Ryokan/Guesthouse: 122 (17%)
- Hostels: 71 (10%)
- Ryokan (explicitly tagged): 14 (2%)

**Data quality:** 90% have names, 35% have English names, 10% have room counts. OSM coverage is strong in central Kyoto but may undercount smaller establishments in peripheral wards.

### 2. Key Findings

#### Finding 1: Hotels are more scenic-concentrated than minpaku

| Metric | Hotels | Minpaku (units) | Gap |
|--------|--------|-----------------|-----|
| In scenic zones | 85.0% | 68.3% | +16.7pp |
| In commercial zones | 74.3% | 44.5% | +29.8pp |
| Commercial + Scenic | 71.6% | 41.6% | +30.0pp |
| Residential + Scenic | 9.1% | 17.8% | -8.7pp |

Hotels overwhelmingly cluster in the **commercial-scenic intersection** (71.6%), the regulatory sweet spot where zoning permits high-intensity use and scenic designation provides tourist-attracting heritage proximity. Minpaku, by contrast, spread more widely into residential fabric — nearly twice the residential-scenic share of hotels (17.8% vs 9.1%).

**Interpretation:** Hotels and minpaku respond to the same tourism gravity (scenic districts), but hotels are channeled almost entirely through commercial zoning. Minpaku operators, facing lower capital barriers, access the scenic premium through residential zones — where friction with existing communities is highest.

#### Finding 2: The two sectors co-locate intensely

| Proximity metric | Value |
|------------------|-------|
| Minpaku → nearest hotel (median) | 165 m |
| Hotel → nearest minpaku (median) | 125 m |
| Minpaku within 250m of a hotel | 63.5% |
| Hotels within 250m of a minpaku | 79.3% |
| Minpaku within 1km of a hotel | 93.2% |

The median minpaku building is just 165 meters from the nearest hotel. Nearly 80% of hotels have a minpaku within 250 meters. This is spatial **co-location**, not substitution — both accommodation types are drawn to the same neighborhoods by the same underlying demand.

**Interpretation:** Minpaku are not filling geographic gaps left by hotels. They are adding supply into areas already served by traditional accommodation. This pattern suggests **competition** more than **complementarity** — particularly in the commercial-scenic core where both are densest.

#### Finding 3: Minpaku's residential penetration is distinctive

The clearest spatial difference between the two sectors is not where they both cluster, but where minpaku go alone:

| Zone class | Hotels | Minpaku |
|------------|--------|---------|
| Commercial | 74.3% | 44.5% |
| Residential | 17.9% | 37.2% |
| Industrial | 5.4% | 15.6% |

Minpaku have more than double the residential-zone share of hotels, and nearly triple the industrial-zone share. This reflects the fundamental regulatory asymmetry: hotels require specific zoning permits and building standards, while minpaku registrations are permitted across zone types (with operating restrictions).

The **residential-scenic friction zone** (residential zoning inside scenic districts) is where the policy tension is sharpest: 17.8% of minpaku occupy this space vs only 9.1% of hotels. These are neighborhoods where traditional community character is both legally protected and commercially pressured.

#### Finding 4: Accommodation type determines regulatory positioning

| Type | Count | Scenic % | Commercial % | Residential % |
|------|-------|----------|-------------|--------------|
| Hotel | 493 | 85.0% | 79.1% | 15.0% |
| Ryokan/Guesthouse | 122 | 83.6% | 54.9% | 31.1% |
| Hostel | 71 | 84.5% | 70.4% | 16.9% |
| Ryokan (tagged) | 14 | 100.0% | 92.9% | 7.1% |
| **Minpaku** | **1,116** | **68.3%** | **44.5%** | **37.2%** |

A regulatory gradient emerges: traditional ryokans occupy the most commercially-zoned, scenic-concentrated positions (100% scenic, 93% commercial). Hotels follow closely. Guesthouses and hostels occupy a middle ground. Minpaku sit at the opposite end — the most residentially dispersed, least commercially concentrated.

This gradient reflects capital requirements: traditional hospitality requires purpose-built facilities on commercially-zoned land, while minpaku can operate from existing residential stock.

### 3. Clustering Patterns

**Three spatial regimes are visible:**

1. **Central scenic core** (Shimogyo, Nakagyo, Higashiyama): Highest density of both hotels and minpaku. Commercial zoning dominates. The two sectors directly overlap and compete for the same tourist geography.

2. **Residential scenic fringe** (Kamigyo, Sakyo, Kita): Hotels are sparse; minpaku fill the gap. These wards have 15-80x more minpaku than hotels. This is where minpaku serve as the primary tourist accommodation channel — and where residential friction is most likely.

3. **Peripheral wards** (Ukyo, Yamashina, Fushimi, Nishikyo): Low density for both. Tourism infrastructure is thin. The few minpaku here often serve different demand (rural tourism, family visits) than central-city operators.

### 4. Regulatory Interactions

The spatial data reveals how Kyoto's regulatory layers interact differently with each accommodation type:

**Zoning (用途地域):** Functions as a hard constraint for hotels (74% commercial) but a soft constraint for minpaku (45% commercial). The Housing Accommodation Business Act permits minpaku in residential zones with operating restrictions (180-day cap, restricted hours in some areas), creating a regulatory arbitrage that hotels cannot access.

**Scenic districts (景観地区):** Function as a gravitational attractor for both types. Hotels are +16.7pp more scenic-concentrated, but this reflects their commercial-zone channeling (commercial zones within scenic districts are the most tourist-proximate locations). Minpaku's 68.3% scenic share, while lower, is striking given their broader residential distribution.

**The interaction effect:** Hotels are concentrated where **both** regulatory layers align (commercial + scenic = 71.6%). Minpaku create pressure where the layers **conflict** (residential + scenic = 17.8%) — zones designed for community preservation that are also commercially attractive for tourism.

### 5. Pseudo-Hotel Buildings

A **pseudo-hotel** is a single address with multiple minpaku registrations operating at a scale comparable to traditional accommodation — effectively a hotel built through the minpaku registration channel.

**Definition used:** >=5 units AND commercial zone AND scenic district.

| Metric | Value |
|--------|-------|
| Pseudo-hotels found | 24 buildings |
| Total units in pseudo-hotels | 252 |
| Share of all minpaku units | 22.6% |
| Share of all buildings | 4.1% |
| Largest pseudo-hotel | 44 units (Higashiyama) |11

**4.1% of buildings account for 22.6% of all registrations.** This extreme concentration means that nearly a quarter of Kyoto's minpaku supply operates from just 24 addresses — all commercially zoned, all inside scenic districts, all functionally indistinguishable from hotels in their neighborhood impact.

**Proximity to real hotels:**

| Stacking tier | Buildings | Median distance to hotel |
|---------------|-----------|------------------------|
| 1 unit (single) | 464 | 184 m |
| 3-5 units | 49 | 106 m |
| 10+ units | 15 | 121 m |
| 20+ units | 3 | 163 m |

High-stacking buildings are **closer** to hotels than single-unit buildings — they cluster in the same commercial-scenic core. The largest pseudo-hotel (44 units) is just 22 meters from the nearest real hotel.

**Regulatory implication:** These buildings demonstrate that the minpaku registration system, designed for residential-scale accommodation, is being used to create commercial-scale operations. The regulatory asymmetry is significant: hotels must meet fire codes, accessibility standards, and zoning requirements that minpaku registrations do not. A 44-unit minpaku building 22 meters from a hotel is subject to different regulatory standards despite comparable neighborhood impact.

**Broader stacking picture:**

| Zone class | 3+ unit buildings | Total stacked units | Avg units/building |
|------------|-------------------|--------------------|--------------------|
| Commercial | 49 | 343 | 7.0 |
| Residential | 23 | 149 | 6.5 |
| Industrial | 8 | 63 | 7.9 |

Stacking is not limited to commercial zones. 23 buildings with 3+ units sit in residential zones, contributing 149 units in neighborhoods designed for lower-intensity use. The industrial-zone stacking (avg 7.9 units) suggests conversion of former commercial/industrial buildings into multi-unit tourist accommodation.

### 6. Limitations

1. **OSM coverage bias**: OpenStreetMap data is crowdsourced and likely underrepresents smaller establishments, particularly family-run ryokans and budget hostels in peripheral areas. Central Kyoto coverage is stronger.
2. **No temporal dimension for hotels**: Unlike minpaku (which have registration dates), hotel data represents current footprint without opening/closing dates. We cannot compare growth trajectories directly.
3. **Classification ambiguity**: The boundary between "guest_house" and "ryokan" in OSM tagging is subjective. Some traditional ryokans may be tagged as hotels or guest houses.
4. **Different population definitions**: Minpaku data is a complete census of registered operators. Hotel data is a crowdsourced sample. Direct count comparisons should be interpreted cautiously.
5. **No capacity normalization**: A 300-room hotel and a 3-room guesthouse are each counted as one facility. Room-level comparison would change the competitive picture substantially.
