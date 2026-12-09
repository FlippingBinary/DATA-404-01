# Pharmacy Transit Accessibility in Atlanta

DATA 404 – Advanced Python for AI & Data Science · Project 3 (Urban Mobility, Transportation Access & Social Equity)
Team: Amleset Abrhale · Jonathan Musselwhite · Olawumi O. Oladapo
Repository: https://github.com/FlippingBinary/DATA-404-01

**Question.** Where is pharmacy access by walking and MARTA transit limited in the City of Atlanta? Which communities face the largest modeled gaps, and how do those gaps relate to income and race?

**Analytical time frame.** MARTA's scheduled service (GTFS feed in effect in August 2026), OpenStreetMap pharmacies and streets as downloaded by the team in fall 2026, and ACS 2024 five-year estimates (2020–2024), all on 2024 NSA/NPU boundaries.

## Repository layout

```
data/raw/          inputs produced by the network stage (see "Pipeline")
data/processed/    analysis tables written by src/build_index.py
src/               pipeline scripts
dashboard/app.py   Streamlit dashboard
figures/           report/slide figures (src/make_figures.py)
results/stats.json every statistic quoted in the report
docs/              report and slides
```

## Pipeline

| Stage | Script | What it does | Output |
|---|---|---|---|
| 0 | `src/collect_data.py` | Exploratory: tags MARTA ArcGIS stops with GEOIDs of 23 ACS geographies to choose a unit of analysis | `granularity_overview.csv`, `marta_stops_with_demographic_geoids.*` |
| 1 | `src/analyze_pharmacies.py` | Downloads NSA polygons and ACS 2024 race and income data (ARC ArcGIS), pharmacies (OSM Overpass), MARTA GTFS, and the OSM walk network (osmnx). Builds bus and rail graphs capped at 2 transfers and runs multi-source Dijkstra from every intersection | `nsa_pharmacy_access.csv`, `bus_stop_pharmacy_walk.csv`, `intersection_pharmacy_access.csv`, `pharmacies.geojson` |
| 1b | `src/verify_paths.py "NSA I03"` | Prints the full bus path for one NSA, for spot-checking | console |
| 2 | `src/build_index.py` | Cleans the data, builds the access index (equal-weight and PCA), the separate vulnerability profile, correlations, OLS with HC3 errors, sensitivity checks, clustering and the frequency scenario | `data/processed/*.csv`, `results/stats.json` |
| 3 | `src/make_figures.py` | Draws every figure | `figures/*.png` |
| 4 | `dashboard/app.py` | Interactive Streamlit dashboard (also deployable on Streamlit Community Cloud with `dashboard/app.py` as the main file; `dashboard/requirements.txt` lists its packages) | browser |

## Setup and run (PyCharm or terminal)

```bash
python -m venv .venv && source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements.txt
# Stage 1 needs internet access and takes a while (walk network download, cached afterwards);
# it writes the data/raw/ tables directly:
python src/analyze_pharmacies.py
# Stages 2–4 run offline from data/raw/:
python src/build_index.py
python src/make_figures.py
streamlit run dashboard/app.py
```

In PyCharm: open the folder, set the interpreter to `.venv`, and run `build_index.py` and then `make_figures.py`. For the dashboard, create a run configuration with module `streamlit` and parameters `run dashboard/app.py`.

If you use [mise](https://mise.jdx.dev), every stage has a task instead: `mise run collect` (stage 0), `mise run pharmacies` (stage 1), `mise run verify 'NSA I03'` (stage 1b), `mise run index` (stage 2), `mise run figures` (stage 3), and `mise run dashboard` (stage 4).

**Demo backup.** If the venue's Wi-Fi fails, every stage after stage 1 runs offline. The dashboard's map tab needs internet only for its base tiles. Static versions of every view are in `figures/`.

## Data sources

| Source | Access | Records used |
|---|---|---|
| MARTA GTFS static feed | itsmarta.com/google_transit_feed/google_transit.zip | 2,514 bus stops inside city NSAs; bus and rail graphs |
| OpenStreetMap pharmacies | Overpass API (`amenity=pharmacy`, `healthcare=pharmacy`, `shop=chemist`) | 115 features → 107 after cleaning |
| OpenStreetMap walk network | osmnx `network_type="walk"`, metro bounding box | all intersections with 3 or more segments, city part |
| ACS 2024 race/ethnicity and income by NSA | Atlanta Regional Commission ArcGIS FeatureServer, layer 16 | 103 NSAs |
| MARTA_Stops (ArcGIS) | ArcGIS REST query | 2,000 records (service cap; used only for mapping) |

## Method in one paragraph

**Access** and **vulnerability** are two separate constructs. The *Pharmacy Transit Accessibility Index* uses access variables only: average walk, bus-trip and rail-trip distance to the nearest pharmacy (averaged over every intersection in the NSA), plus the share of the NSA's bus stops within a 10-minute walk (0.5 mi) of a pharmacy. Each variable is z-scored and oriented so that higher means better; the four are averaged with equal weights and rescaled to 0–100. The *vulnerability profile* uses only income and race variables. The two are related with Spearman correlations and a small OLS model (index ~ economic vulnerability + distance to downtown) with HC3 standard errors, plus a multicollinearity check (pairwise predictor correlations and VIFs). Robustness checks: PCA weights, dropping one component at a time, 1,000 random weight sets, and a centroid-only version. NPU values are population-weighted roll-ups of NSA values.

## Limitations

Results describe modeled potential access, not actual trips or health outcomes. OSM pharmacy listings may be out of date: six Rite Aid locations are still listed although the chain closed in 2025. Scenario headways and bus speed are assumptions, not GTFS-derived frequencies. ACS figures are estimates with margins of error. See the report for the full list.
