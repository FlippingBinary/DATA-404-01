# /// script
# requires-python = ">=3.13"
# dependencies = [
#     "numpy",
#     "pandas",
#     "scikit-learn",
#     "scipy",
# ]
# ///
"""Stage 2: Healthcare (pharmacy) Transit Accessibility Index + statistics.

Reads the tables produced by analyze_pharmacies.py (data/raw/) and writes:
  data/processed/nsa_analysis.csv     one row per NSA: access components,
                                      index (equal-weight + PCA), vulnerability,
                                      scenario travel times, cluster
  data/processed/npu_analysis.csv     population-weighted roll-up to 25 NPUs
  data/processed/pharmacies_clean.csv de-duplicated pharmacy list
  results/stats.json                  every number quoted in the report

Dependencies: pandas, numpy, scipy, scikit-learn (no GIS stack needed).
Run from the repository root or src/:  python src/build_index.py
"""

import json
import math
from pathlib import Path

import numpy as np
import pandas as pd
from scipy import stats
from sklearn.cluster import KMeans
from sklearn.decomposition import PCA
from sklearn.metrics import adjusted_rand_score, silhouette_score

ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / "data" / "raw"
OUT = ROOT / "data" / "processed"
RES = ROOT / "results"
OUT.mkdir(parents=True, exist_ok=True)
RES.mkdir(parents=True, exist_ok=True)

RNG = np.random.default_rng(404)
WALK_MPH = 3.0  # standard pedestrian planning speed
BUS_MPH = 12.0  # assumed average in-service bus speed incl. stops
BASE_HEADWAY_MIN = 30.0  # assumed typical MARTA local-bus headway
SCENARIO_HEADWAY_MIN = 15.0  # frequency doubled
TRIP_THRESHOLD_MIN = 30.0
HALF_MILE = 0.5  # 10-minute walk at 3 mph
FIVE_POINTS = (33.7539, -84.3916)  # downtown reference (Five Points station)

# Team-defined geographic grouping used for the proposal's success criterion.
WESTSIDE = set("GHIJKLT")
SOUTHSIDE = set("PQRSVXYZ")

ACCESS_COMPONENTS = {
    # column: (label, higher_is_better)
    "walk_avg_mi": ("Avg. walk distance (all intersections)", False),
    "bus_avg_mi": ("Avg. bus-trip distance (all intersections)", False),
    "rail_avg_mi": ("Avg. rail-trip distance (all intersections)", False),
    "pct_stops_10min": ("Bus stops within 10-min walk of a pharmacy", True),
}

S = {}  # stats collected for the report


def zscore(s: pd.Series) -> pd.Series:
    return (s - s.mean()) / s.std(ddof=0)


def to_0_100(s: pd.Series) -> pd.Series:
    return 100 * (s - s.min()) / (s.max() - s.min())


# ---------------------------------------------------------------------------
# Georgia West (EPSG:26967) -> WGS84, so pharmacies can be mapped without pyproj
# ---------------------------------------------------------------------------


def ga_west_to_lonlat(x: float, y: float) -> tuple[float, float]:
    a, f = 6378137.0, 1 / 298.257222101
    k0, lat0, lon0 = 0.9999, math.radians(30.0), math.radians(-84 - 10 / 60)
    fe, fn = 700000.0, 0.0
    e2 = f * (2 - f)
    ep2 = e2 / (1 - e2)

    def merid(phi):
        return a * (
            (1 - e2 / 4 - 3 * e2**2 / 64 - 5 * e2**3 / 256) * phi
            - (3 * e2 / 8 + 3 * e2**2 / 32 + 45 * e2**3 / 1024) * math.sin(2 * phi)
            + (15 * e2**2 / 256 + 45 * e2**3 / 1024) * math.sin(4 * phi)
            - (35 * e2**3 / 3072) * math.sin(6 * phi)
        )

    m = merid(lat0) + (y - fn) / k0
    mu = m / (a * (1 - e2 / 4 - 3 * e2**2 / 64 - 5 * e2**3 / 256))
    e1 = (1 - math.sqrt(1 - e2)) / (1 + math.sqrt(1 - e2))
    phi1 = (
        mu
        + (3 * e1 / 2 - 27 * e1**3 / 32) * math.sin(2 * mu)
        + (21 * e1**2 / 16 - 55 * e1**4 / 32) * math.sin(4 * mu)
        + (151 * e1**3 / 96) * math.sin(6 * mu)
    )
    c1 = ep2 * math.cos(phi1) ** 2
    t1 = math.tan(phi1) ** 2
    n1 = a / math.sqrt(1 - e2 * math.sin(phi1) ** 2)
    r1 = a * (1 - e2) / (1 - e2 * math.sin(phi1) ** 2) ** 1.5
    d = (x - fe) / (n1 * k0)
    lat = phi1 - (n1 * math.tan(phi1) / r1) * (
        d**2 / 2
        - (5 + 3 * t1 + 10 * c1 - 4 * c1**2 - 9 * ep2) * d**4 / 24
        + (61 + 90 * t1 + 298 * c1 + 45 * t1**2 - 252 * ep2 - 3 * c1**2) * d**6 / 720
    )
    lon = lon0 + (
        d
        - (1 + 2 * t1 + c1) * d**3 / 6
        + (5 - 2 * c1 + 28 * t1 - 3 * c1**2 + 8 * ep2 + 24 * t1**2) * d**5 / 120
    ) / math.cos(phi1)
    return math.degrees(lon), math.degrees(lat)


def haversine_mi(lat1, lon1, lat2, lon2):
    r = 3958.8
    p1, p2 = np.radians(lat1), np.radians(lat2)
    dphi, dl = p2 - p1, np.radians(lon2 - lon1)
    h = np.sin(dphi / 2) ** 2 + np.cos(p1) * np.cos(p2) * np.sin(dl / 2) ** 2
    return 2 * r * np.arcsin(np.sqrt(h))


# ---------------------------------------------------------------------------
# OLS with HC3 robust standard errors (no statsmodels dependency)
# ---------------------------------------------------------------------------


def ols(y: pd.Series, X: pd.DataFrame) -> dict:
    Xc = np.column_stack([np.ones(len(X)), X.to_numpy(float)])
    yv = y.to_numpy(float)
    n, k = Xc.shape
    xtx_inv = np.linalg.inv(Xc.T @ Xc)
    beta = xtx_inv @ Xc.T @ yv
    resid = yv - Xc @ beta
    h = np.einsum("ij,jk,ik->i", Xc, xtx_inv, Xc)
    meat = Xc.T @ (Xc * (resid**2 / (1 - h) ** 2)[:, None])
    cov = xtx_inv @ meat @ xtx_inv
    se = np.sqrt(np.diag(cov))
    t = beta / se
    p = 2 * stats.t.sf(np.abs(t), df=n - k)
    ss_res, ss_tot = (resid**2).sum(), ((yv - yv.mean()) ** 2).sum()
    r2 = 1 - ss_res / ss_tot
    adj = 1 - (1 - r2) * (n - 1) / (n - k)
    # Breusch-Pagan (Koenker) heteroskedasticity test
    u2 = resid**2
    g = np.linalg.lstsq(Xc, u2, rcond=None)[0]
    r2_aux = 1 - ((u2 - Xc @ g) ** 2).sum() / ((u2 - u2.mean()) ** 2).sum()
    bp = n * r2_aux
    bp_p = stats.chi2.sf(bp, k - 1)
    # Cook's distance
    mse = ss_res / (n - k)
    cooks = (resid**2 / (k * mse)) * (h / (1 - h) ** 2)
    names = ["const", *X.columns]
    # VIFs
    vif = {}
    for i, c in enumerate(X.columns):
        others = X.drop(columns=c)
        if others.shape[1] == 0:
            vif[c] = 1.0
            continue
        Xo = np.column_stack([np.ones(n), others.to_numpy(float)])
        fit = np.linalg.lstsq(Xo, X[c].to_numpy(float), rcond=None)[0]
        rr = X[c].to_numpy(float) - Xo @ fit
        r2c = 1 - (rr**2).sum() / ((X[c] - X[c].mean()) ** 2).sum()
        vif[c] = float(1 / (1 - r2c))
    return {
        "n": int(n),
        "coef": {nm: float(b) for nm, b in zip(names, beta)},
        "se_hc3": {nm: float(s) for nm, s in zip(names, se)},
        "p": {nm: float(pp) for nm, pp in zip(names, p)},
        "ci95": {
            nm: [float(b - 1.984 * s), float(b + 1.984 * s)]
            for nm, b, s in zip(names, beta, se)
        },
        "r2": float(r2),
        "adj_r2": float(adj),
        "breusch_pagan": float(bp),
        "breusch_pagan_p": float(bp_p),
        "shapiro_p_resid": float(stats.shapiro(resid).pvalue),
        "max_cooks_d": float(cooks.max()),
        "n_cooks_gt_4_over_n": int((cooks > 4 / n).sum()),
        "vif": vif,
        "resid": resid,
        "fitted": yv - resid,
    }


# ---------------------------------------------------------------------------
# 1. Load and clean
# ---------------------------------------------------------------------------

nsa = pd.read_csv(RAW / "nsa_pharmacy_access.csv")
stops = pd.read_csv(RAW / "bus_stop_pharmacy_walk.csv")
ph_raw = json.loads((RAW / "pharmacies.geojson").read_text())

S["n_nsa_raw"] = len(nsa)
S["n_stops_in_city"] = len(stops)
S["n_stops_no_nsa"] = int(stops.nsa_name.isna().sum())
S["stop_walk_median_mi"] = float(stops.walk_mi.median())
S["stop_walk_mean_mi"] = float(stops.walk_mi.mean())
S["pct_stops_within_half_mile"] = float((stops.walk_mi <= HALF_MILE).mean() * 100)
S["pct_stops_beyond_1_mile"] = float((stops.walk_mi > 1).mean() * 100)
S["pct_stops_beyond_2_mile"] = float((stops.walk_mi > 2).mean() * 100)

# --- pharmacies: dedupe node/way duplicates, drop non-pharmacy tags --------
rows = []
for f in ph_raw["features"]:
    p = f["properties"]
    x, y = f["geometry"]["coordinates"]
    lon, lat = ga_west_to_lonlat(x, y)
    rows.append({**p, "x": x, "y": y, "lon": lon, "lat": lat})
ph = pd.DataFrame(rows)
S["n_pharmacy_features_raw"] = len(ph)

non_pharmacy = ph.name.fillna("").str.contains("Emission", case=False)
S["n_non_pharmacy_removed"] = int(non_pharmacy.sum())
S["non_pharmacy_names"] = ph.loc[non_pharmacy, "name"].tolist()
ph = ph[~non_pharmacy].copy()


def brand(name: str) -> str:
    n = (name or "").lower()
    for b in ("cvs", "walgreens", "publix", "kroger", "walmart", "rite aid"):
        if b in n:
            return b
    return n


ph["brand"] = ph.name.map(brand)
keep = np.ones(len(ph), bool)
xy = ph[["x", "y"]].to_numpy()
br = ph.brand.to_numpy()
dupe_pairs = []
for i in range(len(ph)):
    if not keep[i]:
        continue
    for j in range(i + 1, len(ph)):
        if keep[j] and br[i] == br[j] and np.hypot(*(xy[i] - xy[j])) < 60:
            keep[j] = False
            dupe_pairs.append(
                (ph.name.iloc[i], round(float(np.hypot(*(xy[i] - xy[j]))), 1))
            )
ph_clean = ph[keep].copy()
S["n_duplicates_removed"] = int((~keep).sum())
S["n_pharmacies_clean"] = len(ph_clean)
S["n_rite_aid_listed"] = int((ph_clean.brand == "rite aid").sum())
S["brand_counts"] = ph_clean.brand.value_counts().head(8).to_dict()
ph_clean.drop(columns=["x", "y"]).to_csv(OUT / "pharmacies_clean.csv", index=False)

# --- NSA table ---------------------------------------------------------------
nsa["npu"] = nsa.nsa_name.str[4]
nsa["region"] = np.where(
    nsa.npu.isin(WESTSIDE),
    "Westside",
    np.where(nsa.npu.isin(SOUTHSIDE), "Southside", "North/East/Central"),
)

stop_agg = stops.groupby("nsa_name").agg(
    n_bus_stops=("stop_id", "size"),
    stop_walk_median_mi=("walk_mi", "median"),
    pct_stops_10min=("walk_mi", lambda s: 100 * (s <= HALF_MILE).mean()),
)
nsa = nsa.merge(stop_agg, how="left", left_on="nsa_name", right_index=True)
S["nsa_without_bus_stops"] = nsa.loc[nsa.n_bus_stops.isna(), "nsa_name"].tolist()
nsa["n_bus_stops"] = nsa.n_bus_stops.fillna(0)
# no stop inside the NSA = no stop-based access from inside it
nsa["pct_stops_10min"] = nsa.pct_stops_10min.fillna(0.0)
nsa["stops_per_1k_res"] = np.where(
    nsa.tot_pop_2024 > 0, 1000 * nsa.n_bus_stops / nsa.tot_pop_2024, np.nan
)
nsa["walk_spread_mi"] = nsa.walk_worst_mi - nsa.walk_best_mi

# Rite Aid exposure (chain closed nationally in 2025; OSM may still list stores)
rite_ids = set(
    ph_clean.loc[ph_clean.brand == "rite aid"].apply(
        lambda r: f"{r.osm_type}/{r.osm_id}", axis=1
    )
)
ref_cols = [c for c in nsa.columns if c.endswith("pharmacy_osm")]
S["nsa_referencing_rite_aid"] = sorted(
    nsa.loc[nsa[ref_cols].isin(rite_ids).any(axis=1), "nsa_name"].tolist()
)

# Missing data audit
S["missing_med_income"] = nsa.loc[nsa.med_hh_income_2024.isna(), "nsa_name"].tolist()
S["zero_pop_nsa"] = nsa.loc[nsa.tot_pop_2024 == 0, "nsa_name"].tolist()
S["n_npu"] = int(nsa.npu.nunique())
S["total_pop"] = int(nsa.tot_pop_2024.sum())

# ---------------------------------------------------------------------------
# 2. Approximate NSA location (for a distance-to-downtown control)
#    Mean coordinate of the pharmacies each NSA's model rows reference,
#    validated against mean bus-stop coordinates where those exist.
# ---------------------------------------------------------------------------
ph_all = ph.copy()
ph_all["key"] = ph_all.osm_type + "/" + ph_all.osm_id.astype(str)
loc = ph_all.set_index("key")[["lat", "lon"]]
pt_cols = [
    "nearest_pharmacy_osm",
    "walk_best_pharmacy_osm",
    "bus_best_pharmacy_osm",
    "walk_worst_pharmacy_osm",
]
lat_proxy, lon_proxy = [], []
for _, r in nsa.iterrows():
    keys = [r[c] for c in pt_cols if r[c] in loc.index]
    lat_proxy.append(loc.loc[keys, "lat"].mean())
    lon_proxy.append(loc.loc[keys, "lon"].mean())
nsa["lat_proxy"], nsa["lon_proxy"] = lat_proxy, lon_proxy
nsa["dist_downtown_mi"] = haversine_mi(nsa.lat_proxy, nsa.lon_proxy, *FIVE_POINTS)

g = json.loads((RAW / "marta_stops_with_demographic_geoids.geojson").read_text())
sc = pd.DataFrame(
    [
        (int(f["properties"]["stop_id"]), *f["geometry"]["coordinates"][:2])
        for f in g["features"]
        if f["geometry"]
    ],
    columns=["stop_id", "lon", "lat"],
)
S["arcgis_stop_records"] = len(sc)
st_xy = stops.merge(sc, on="stop_id").groupby("nsa_name")[["lat", "lon"]].mean()
chk = nsa.set_index("nsa_name").join(st_xy, how="inner")
chk["dd_stops"] = haversine_mi(chk.lat, chk.lon, *FIVE_POINTS)
S["location_proxy_validation_n"] = len(chk)
S["location_proxy_validation_r"] = float(chk.dd_stops.corr(chk.dist_downtown_mi))
S["location_proxy_validation_mae_mi"] = float(
    (chk.dd_stops - chk.dist_downtown_mi).abs().mean()
)

# ---------------------------------------------------------------------------
# 3. Healthcare (pharmacy) Transit Accessibility Index - access variables ONLY
# ---------------------------------------------------------------------------
oriented = pd.DataFrame(index=nsa.index)
for col, (_, higher_better) in ACCESS_COMPONENTS.items():
    z = zscore(nsa[col])
    oriented[col] = z if higher_better else -z
comp_cols = list(ACCESS_COMPONENTS)

nsa["access_index"] = to_0_100(oriented.mean(axis=1))
S["component_corr"] = oriented.corr().round(3).to_dict()
alpha_k = len(comp_cols)
item_var = oriented.var(ddof=1).sum()
tot_var = oriented.sum(axis=1).var(ddof=1)
S["cronbach_alpha"] = float(alpha_k / (alpha_k - 1) * (1 - item_var / tot_var))

pca = PCA().fit(oriented)
load1 = pca.components_[0] * np.sign(pca.components_[0].sum())
S["pca_explained"] = [float(v) for v in pca.explained_variance_ratio_]
S["pca_loadings_pc1"] = dict(zip(comp_cols, map(float, load1)))
w_pca = np.abs(load1) / np.abs(load1).sum()
S["pca_weights"] = dict(zip(comp_cols, map(float, w_pca)))
nsa["access_index_pca"] = to_0_100(oriented @ w_pca)

nsa["access_tier"] = pd.qcut(
    nsa.access_index,
    5,
    labels=["Q1 lowest", "Q2", "Q3", "Q4", "Q5 highest"],
)

# ---------------------------------------------------------------------------
# 4. Robustness (sensitivity) assessment
# ---------------------------------------------------------------------------
base_rank = nsa.access_index.rank()
bottom = lambda s, k=10: set(s.nsmallest(k).index)  # noqa: E731
base_bottom = bottom(nsa.access_index)
base_bottom_q = set(nsa.index[nsa.access_index <= nsa.access_index.quantile(0.2)])

sens = {}
sens["pca"] = {
    "spearman": float(stats.spearmanr(nsa.access_index, nsa.access_index_pca)[0]),
    "bottom10_overlap": len(base_bottom & bottom(nsa.access_index_pca)),
}
for c in comp_cols:
    alt = oriented.drop(columns=c).mean(axis=1)
    sens[f"drop_{c}"] = {
        "spearman": float(stats.spearmanr(nsa.access_index, alt)[0]),
        "bottom10_overlap": len(base_bottom & bottom(alt)),
    }
rand_rho, rand_overlap, rand_quint = [], [], []
for _ in range(1000):
    w = RNG.dirichlet(np.ones(len(comp_cols)))
    alt = oriented @ w
    rand_rho.append(stats.spearmanr(nsa.access_index, alt)[0])
    rand_overlap.append(len(base_bottom & bottom(alt)))
    q = set(nsa.index[alt <= alt.quantile(0.2)])
    rand_quint.append(len(base_bottom_q & q) / len(base_bottom_q))
sens["random_weights"] = {
    "n_draws": 1000,
    "spearman_median": float(np.median(rand_rho)),
    "spearman_p05": float(np.percentile(rand_rho, 5)),
    "bottom10_overlap_median": float(np.median(rand_overlap)),
    "bottom10_overlap_p05": float(np.percentile(rand_overlap, 5)),
    "bottom_quintile_retained_median": float(np.median(rand_quint)),
}
# centroid (single-origin) model vs multi-origin model
cent = pd.DataFrame(
    {
        "walk": -zscore(nsa.straight_line_mi),
        "bus": -zscore(nsa.bus_total_mi),
        "rail": -zscore(nsa.rail_total_mi),
        "stop": zscore(nsa.pct_stops_10min),
    }
).mean(axis=1)
sens["centroid_model"] = {
    "spearman": float(stats.spearmanr(nsa.access_index, cent)[0]),
    "bottom10_overlap": len(base_bottom & bottom(cent)),
    "bus_centroid_vs_avg_spearman": float(
        stats.spearmanr(nsa.bus_total_mi, nsa.bus_avg_mi)[0]
    ),
    "median_walk_spread_mi": float(nsa.walk_spread_mi.median()),
    "n_nsa_spread_gt_2mi": int((nsa.walk_spread_mi > 2).sum()),
}
nsa["access_index_centroid"] = to_0_100(cent)
# per-draw frequency each NSA lands in the bottom 10
freq = np.zeros(len(nsa))
for _ in range(1000):
    w = RNG.dirichlet(np.ones(len(comp_cols)))
    alt = oriented @ w
    freq[list(alt.nsmallest(10).index)] += 1
nsa["pct_draws_bottom10"] = freq / 10  # percent of 1000
S["sensitivity"] = sens
S["random_rho_draws"] = [float(r) for r in rand_rho]

# ---------------------------------------------------------------------------
# 5. Community Vulnerability Profile (separate construct: income + race)
# ---------------------------------------------------------------------------
pop = nsa[nsa.tot_pop_2024 > 0].copy()
econ_parts = pd.DataFrame(
    {
        "inc": -zscore(np.log(pop.med_hh_income_2024)),
        "pci": -zscore(np.log(pop.per_capita_income_2024)),
        "lt35": zscore(pop.pct_hh_income_under_35k_2024),
    }
)
pop["econ_vulnerability"] = econ_parts.mean(axis=1, skipna=True)  # A01/B05 lack median
nsa = nsa.merge(
    pop[["econ_vulnerability"]], left_index=True, right_index=True, how="left"
)
pop = nsa[nsa.tot_pop_2024 > 0].copy()
pop["majority_black"] = pop.pct_nh_black_2024 > 50
S["n_analysis"] = len(pop)
S["n_majority_black"] = int(pop.majority_black.sum())

# ---------------------------------------------------------------------------
# 6. Relationship analysis
# ---------------------------------------------------------------------------
corr = {}
vul_vars = {
    "med_hh_income_2024": "Median household income",
    "per_capita_income_2024": "Per-capita income",
    "pct_hh_income_under_35k_2024": "% households < $35k",
    "econ_vulnerability": "Economic vulnerability score",
    "pct_nh_black_2024": "% Black (non-Hispanic)",
    "pct_nh_white_2024": "% White (non-Hispanic)",
    "pct_hispanic_2024": "% Hispanic",
    "dist_downtown_mi": "Distance to downtown (mi)",
}
for v, lab in vul_vars.items():
    d = pop[["access_index", v]].dropna()
    rho, p = stats.spearmanr(d.access_index, d[v])
    r, pr = stats.pearsonr(d.access_index, d[v])
    corr[v] = {
        "label": lab,
        "n": len(d),
        "spearman": float(rho),
        "spearman_p": float(p),
        "pearson": float(r),
        "pearson_p": float(pr),
    }
# Holm correction across the 7 substantive tests
subs = [v for v in vul_vars if v != "dist_downtown_mi"]
ps = np.array([corr[v]["spearman_p"] for v in subs])
order = np.argsort(ps)
holm = np.empty_like(ps)
running = 0
for rank_i, idx in enumerate(order):
    running = max(running, (len(ps) - rank_i) * ps[idx])
    holm[idx] = min(1.0, running)
for v, hp in zip(subs, holm):
    corr[v]["spearman_p_holm"] = float(hp)
S["correlations"] = corr

# Component-level correlations with income and % Black
comp_corr = {}
for c in comp_cols + ["straight_line_mi", "bus_transfers", "pharmacy_count"]:
    comp_corr[c] = {
        "income": float(
            stats.spearmanr(pop[c], pop.med_hh_income_2024, nan_policy="omit")[0]
        ),
        "black": float(stats.spearmanr(pop[c], pop.pct_nh_black_2024)[0]),
    }
S["component_correlations"] = comp_corr

# Regression: small, theory-driven (instructor feedback #7)
reg = pop.dropna(subset=["econ_vulnerability", "dist_downtown_mi"]).copy()
reg["z_vuln"] = zscore(reg.econ_vulnerability)
reg["z_dist"] = zscore(reg.dist_downtown_mi)
reg["z_black"] = zscore(reg.pct_nh_black_2024)
m1 = ols(reg.access_index, reg[["z_vuln"]])
m2 = ols(reg.access_index, reg[["z_vuln", "z_dist"]])
m3 = ols(reg.access_index, reg[["z_vuln", "z_dist", "z_black"]])
# Multicollinearity check: pairwise Spearman correlations among predictors
# (plus median income for interpretability) and VIFs of each model
mc_vars = {
    "med_hh_income_2024": "Median income",
    "econ_vulnerability": "Economic vulnerability",
    "pct_nh_black_2024": "% Black",
    "dist_downtown_mi": "Distance to downtown",
}
mc = {}
keys = list(mc_vars)
for i, a_ in enumerate(keys):
    for b_ in keys[i + 1 :]:
        d_ = reg[[a_, b_]].dropna()
        r_, p_ = stats.spearmanr(d_[a_], d_[b_])
        mc[f"{a_}|{b_}"] = {
            "a": mc_vars[a_],
            "b": mc_vars[b_],
            "n": len(d_),
            "spearman": float(r_),
            "p": float(p_),
        }
S["multicollinearity"] = {"pairs": mc, "vif_m2": m2["vif"], "vif_m3": m3["vif"]}
for name, m in (("m1", m1), ("m2", m2), ("m3", m3)):
    S[f"ols_{name}"] = {k: v for k, v in m.items() if k not in ("resid", "fitted")}
reg["m2_fitted"], reg["m2_resid"] = m2["fitted"], m2["resid"]
reg[["nsa_name", "access_index", "m2_fitted", "m2_resid"]].to_csv(
    OUT / "regression_m2_fitted.csv", index=False
)
# Robustness: PCA index as outcome, and population-weighted fit
m2_pca = ols(reg.access_index_pca, reg[["z_vuln", "z_dist"]])
S["ols_m2_pca_outcome"] = {
    k: v for k, v in m2_pca.items() if k not in ("resid", "fitted")
}


# Group comparisons
def mw(a, b):
    u, p = stats.mannwhitneyu(a, b, alternative="two-sided")
    rbc = 1 - 2 * u / (len(a) * len(b))  # rank-biserial
    return {
        "n_a": len(a),
        "n_b": len(b),
        "median_a": float(np.median(a)),
        "median_b": float(np.median(b)),
        "U": float(u),
        "p": float(p),
        "rank_biserial": float(-rbc),
    }


S["mw_majority_black"] = mw(
    pop.loc[pop.majority_black, "access_index"],
    pop.loc[~pop.majority_black, "access_index"],
)
ws = pop.region.isin(["Westside", "Southside"])
S["mw_west_south_vs_rest"] = mw(
    pop.loc[ws, "access_index"], pop.loc[~ws, "access_index"]
)
S["crosstab_ws_vs_majority_black"] = {
    "both": int((ws & pop.majority_black).sum()),
    "ws_only": int((ws & ~pop.majority_black).sum()),
    "black_only": int((~ws & pop.majority_black).sum()),
    "neither": int((~ws & ~pop.majority_black).sum()),
}
S["kruskal_region"] = {
    "H": float(stats.kruskal(*[g.access_index for _, g in pop.groupby("region")])[0]),
    "p": float(stats.kruskal(*[g.access_index for _, g in pop.groupby("region")])[1]),
    "medians": pop.groupby("region").access_index.median().round(1).to_dict(),
}
pw = lambda d, c: float(np.average(d[c], weights=d.tot_pop_2024))  # noqa: E731
S["pop_weighted"] = {
    reg_: {
        "access_index": pw(g_, "access_index"),
        "walk_avg_mi": pw(g_, "walk_avg_mi"),
        "bus_avg_mi": pw(g_, "bus_avg_mi"),
        "population": int(g_.tot_pop_2024.sum()),
    }
    for reg_, g_ in [("citywide", pop)] + list(pop.groupby("region"))
}

# Who lives in the lowest-access quintile?
pop["black_pop"] = pop.tot_pop_2024 * pop.pct_nh_black_2024 / 100
pop["white_pop"] = pop.tot_pop_2024 * pop.pct_nh_white_2024 / 100
pop["hisp_pop"] = pop.tot_pop_2024 * pop.pct_hispanic_2024 / 100
pop["asian_pop"] = pop.tot_pop_2024 * pop.pct_nh_asian_2024 / 100
q1 = pop.access_tier == "Q1 lowest"
S["share_in_lowest_quintile"] = {
    grp: float(pop.loc[q1, f"{grp}_pop"].sum() / pop[f"{grp}_pop"].sum() * 100)
    for grp in ("black", "white", "hisp", "asian")
}
S["share_in_lowest_quintile"]["all"] = float(
    pop.loc[q1, "tot_pop_2024"].sum() / pop.tot_pop_2024.sum() * 100
)
tier_tab = pop.groupby("access_tier", observed=True).agg(
    n=("nsa_name", "size"),
    pop=("tot_pop_2024", "sum"),
    black=("black_pop", "sum"),
    white=("white_pop", "sum"),
    hisp=("hisp_pop", "sum"),
    asian=("asian_pop", "sum"),
    med_income=("med_hh_income_2024", "median"),
    walk_avg=("walk_avg_mi", "median"),
    bus_avg=("bus_avg_mi", "median"),
)
tier_tab.to_csv(OUT / "access_tier_summary.csv")
S["tier_table"] = tier_tab.round(2).reset_index().to_dict(orient="records")

# ---------------------------------------------------------------------------
# 7. Clustering (kept only if stable - instructor feedback #8)
# ---------------------------------------------------------------------------
Xc = oriented[comp_cols].to_numpy()
sil = {}
for k in range(2, 7):
    lab = KMeans(k, n_init=50, random_state=0).fit_predict(Xc)
    sil[k] = float(silhouette_score(Xc, lab))
stab = {}
for k in range(2, 7):
    ref = KMeans(k, n_init=50, random_state=0).fit(Xc)
    aris = []
    for b in range(100):
        idx = RNG.choice(len(Xc), len(Xc), replace=True)
        km = KMeans(k, n_init=10, random_state=b).fit(Xc[idx])
        aris.append(adjusted_rand_score(ref.predict(Xc), km.predict(Xc)))
    stab[k] = float(np.mean(aris))
# rule: among k whose silhouette is within 0.02 of the best, take the most
# stable under bootstrap resampling (small n - stability matters more)
near = [k for k in sil if sil[k] >= max(sil.values()) - 0.02]
best_k = max(near, key=lambda k: stab[k])
S["cluster_silhouette"] = sil
S["cluster_bootstrap_ari"] = stab
S["cluster_best_k"] = int(best_k)
km = KMeans(best_k, n_init=50, random_state=0).fit(Xc)
nsa["cluster_raw"] = km.labels_
order_c = nsa.groupby("cluster_raw").access_index.mean().sort_values().index
names_map = {
    2: ["Lower access", "Higher access"],
    3: ["Low access", "Moderate access", "High access"],
    4: ["Low access", "Below average", "Above average", "High access"],
}
labs = names_map.get(best_k, [f"Group {i + 1}" for i in range(best_k)])
nsa["access_cluster"] = nsa.cluster_raw.map(dict(zip(order_c, labs)))
S["cluster_profiles"] = (
    nsa.groupby("access_cluster")
    .agg(
        n=("nsa_name", "size"),
        pop=("tot_pop_2024", "sum"),
        access=("access_index", "mean"),
        walk=("walk_avg_mi", "mean"),
        bus=("bus_avg_mi", "mean"),
        rail=("rail_avg_mi", "mean"),
        stops10=("pct_stops_10min", "mean"),
        black=("pct_nh_black_2024", "mean"),
        income=("med_hh_income_2024", "median"),
    )
    .round(2)
    .reset_index()
    .to_dict(orient="records")
)

# ---------------------------------------------------------------------------
# 8. Scenario: doubled bus frequency in lowest-access NSAs
#    Time to the straight-line-nearest pharmacy via the modeled bus trip:
#    T = walk/3mph + ride/12mph + boardings * headway/2
# ---------------------------------------------------------------------------
boardings = np.where(nsa.bus_ride_mi > 0, nsa.bus_transfers.fillna(0) + 1, 0)
nsa["bus_boardings"] = boardings


def trip_minutes(headway):
    return (
        60 * nsa.bus_walk_mi / WALK_MPH
        + 60 * nsa.bus_ride_mi / BUS_MPH
        + boardings * headway / 2
    )


nsa["bus_trip_min_base"] = trip_minutes(BASE_HEADWAY_MIN)
target = nsa.access_index <= nsa.access_index.quantile(0.25)
nsa["scenario_target"] = target
nsa["bus_trip_min_scenario"] = np.where(
    target, trip_minutes(SCENARIO_HEADWAY_MIN), nsa.bus_trip_min_base
)
nsa["walk_trip_min_avg"] = 60 * nsa.walk_avg_mi / WALK_MPH

scen = {}
pp = nsa[nsa.tot_pop_2024 > 0]
for hw in (20, 30, 45):
    base = trip_minutes(hw)[pp.index]
    sc_ = np.where(target[pp.index], trip_minutes(hw / 2)[pp.index], base)
    within_b = base <= TRIP_THRESHOLD_MIN
    within_s = sc_ <= TRIP_THRESHOLD_MIN
    tgt = target[pp.index]
    scen[f"headway_{hw}"] = {
        "median_min_target_base": float(np.median(base[tgt])),
        "median_min_target_scen": float(np.median(sc_[tgt])),
        "pop_within_30_base_pct": float(
            pp.tot_pop_2024[within_b].sum() / pp.tot_pop_2024.sum() * 100
        ),
        "pop_within_30_scen_pct": float(
            pp.tot_pop_2024[within_s].sum() / pp.tot_pop_2024.sum() * 100
        ),
        "target_pop_within_30_base_pct": float(
            pp.tot_pop_2024[within_b & tgt].sum() / pp.tot_pop_2024[tgt].sum() * 100
        ),
        "target_pop_within_30_scen_pct": float(
            pp.tot_pop_2024[within_s & tgt].sum() / pp.tot_pop_2024[tgt].sum() * 100
        ),
        "nsa_gain_count": int((~within_b & within_s).sum()),
    }
    for thr in (45, 60):
        scen[f"headway_{hw}"][f"target_pop_within_{thr}_base_pct"] = float(
            pp.tot_pop_2024[(base <= thr) & tgt].sum()
            / pp.tot_pop_2024[tgt].sum()
            * 100
        )
        scen[f"headway_{hw}"][f"target_pop_within_{thr}_scen_pct"] = float(
            pp.tot_pop_2024[(sc_ <= thr) & tgt].sum() / pp.tot_pop_2024[tgt].sum() * 100
        )
S["scenario"] = scen
S["scenario_n_target"] = int(target.sum())
S["scenario_target_pop"] = int(nsa.loc[target, "tot_pop_2024"].sum())
S["scenario_target_pct_black_popw"] = float(
    np.average(
        nsa.loc[target & (nsa.tot_pop_2024 > 0), "pct_nh_black_2024"],
        weights=nsa.loc[target & (nsa.tot_pop_2024 > 0), "tot_pop_2024"],
    )
)
S["walk_avg_over_1mi_nsa"] = int((nsa.walk_avg_mi > 1).sum())
S["walk_avg_over_1mi_pop"] = int(nsa.loc[nsa.walk_avg_mi > 1, "tot_pop_2024"].sum())
S["pharmacy_free_nsa"] = int((nsa.pharmacy_count == 0).sum())
S["pharmacy_free_pop"] = int(nsa.loc[nsa.pharmacy_count == 0, "tot_pop_2024"].sum())


# ---------------------------------------------------------------------------
# 9. NPU roll-up (population-weighted; 25 NPUs)
# ---------------------------------------------------------------------------
def npu_row(g_):
    p_ = g_[g_.tot_pop_2024 > 0]
    w_ = p_.tot_pop_2024
    out = {"n_nsa": len(g_), "population": int(w_.sum())}
    for c in [
        "access_index",
        "walk_avg_mi",
        "bus_avg_mi",
        "rail_avg_mi",
        "pct_stops_10min",
        "pct_nh_black_2024",
        "pct_hispanic_2024",
        "pct_nh_white_2024",
        "pct_hh_income_under_35k_2024",
        "econ_vulnerability",
        "bus_trip_min_base",
    ]:
        out[c] = float(np.average(p_[c], weights=w_)) if len(p_) else np.nan
    inc = p_.dropna(subset=["med_hh_income_2024"])
    out["med_hh_income_popw"] = float(
        np.average(inc.med_hh_income_2024, weights=inc.tot_pop_2024)
    )
    out["pharmacies"] = int(g_.pharmacy_count.sum())
    out["region"] = g_.region.iloc[0]
    return pd.Series(out)


npu = nsa.groupby("npu").apply(npu_row, include_groups=False).reset_index()
npu["npu_label"] = "NPU " + npu.npu
npu["access_rank"] = npu.access_index.rank().astype(int)
npu.to_csv(OUT / "npu_analysis.csv", index=False)
rho_npu, p_npu = stats.spearmanr(npu.access_index, npu.med_hh_income_popw)
rho_npu_b, p_npu_b = stats.spearmanr(npu.access_index, npu.pct_nh_black_2024)
S["npu_spearman_income"] = {"rho": float(rho_npu), "p": float(p_npu)}
S["npu_spearman_black"] = {"rho": float(rho_npu_b), "p": float(p_npu_b)}
S["npu_bottom5"] = (
    npu.nsmallest(5, "access_index")[["npu_label", "access_index", "population"]]
    .round(1)
    .to_dict(orient="records")
)
S["npu_top5"] = (
    npu.nlargest(5, "access_index")[["npu_label", "access_index", "population"]]
    .round(1)
    .to_dict(orient="records")
)
S["npu_citywide_access_popw"] = float(
    np.average(npu.access_index, weights=npu.population)
)

S["nsa_bottom10"] = (
    nsa.nsmallest(10, "access_index")[
        [
            "nsa_name",
            "access_index",
            "walk_avg_mi",
            "bus_avg_mi",
            "pct_stops_10min",
            "tot_pop_2024",
            "pct_nh_black_2024",
            "med_hh_income_2024",
            "pct_draws_bottom10",
        ]
    ]
    .round(2)
    .to_dict(orient="records")
)

# descriptive stats table
desc_cols = [
    "tot_pop_2024",
    "pharmacy_count",
    "walk_avg_mi",
    "bus_avg_mi",
    "rail_avg_mi",
    "pct_stops_10min",
    "straight_line_mi",
    "bus_total_mi",
    "bus_transfers",
    "med_hh_income_2024",
    "pct_hh_income_under_35k_2024",
    "pct_nh_black_2024",
    "pct_nh_white_2024",
    "pct_hispanic_2024",
    "access_index",
]
desc = nsa[desc_cols].describe().T[["count", "mean", "std", "min", "50%", "max"]]
desc.to_csv(OUT / "descriptive_stats.csv")
S["descriptive"] = desc.round(2).reset_index().to_dict(orient="records")

nsa.drop(columns=["cluster_raw"]).to_csv(OUT / "nsa_analysis.csv", index=False)
(RES / "stats.json").write_text(json.dumps(S, indent=2, default=str))
print(
    json.dumps(
        {k: v for k, v in S.items() if k != "random_rho_draws"}, indent=1, default=str
    )[:20000]
)
