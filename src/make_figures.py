# /// script
# requires-python = ">=3.13"
# dependencies = [
#     "matplotlib",
#     "numpy",
#     "pandas",
# ]
# ///
"""Stage 3: figures for the report, slides and dashboard backup.

Reads data/processed/*.csv and results/stats.json (from build_index.py),
writes figures/*.png. Dependencies: pandas, numpy, matplotlib.
"""

import json
from pathlib import Path

import matplotlib
import matplotlib.ticker

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
from matplotlib.colors import LinearSegmentedColormap  # noqa: E402
from matplotlib.patches import FancyBboxPatch  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
PROC, FIG, RAW = ROOT / "data" / "processed", ROOT / "figures", ROOT / "data" / "raw"
FIG.mkdir(exist_ok=True)
S = json.loads((ROOT / "results" / "stats.json").read_text())
nsa = pd.read_csv(PROC / "nsa_analysis.csv")
npu = pd.read_csv(PROC / "npu_analysis.csv")
ph = pd.read_csv(PROC / "pharmacies_clean.csv")
stops = pd.read_csv(RAW / "bus_stop_pharmacy_walk.csv")
pop = nsa[nsa.tot_pop_2024 > 0].copy()

# --- palette (validated reference instance, light mode) ---------------------
BLUE, ORANGE, AQUA, YELLOW = "#257de0", "#f47230", "#00b894", "#f2a600"
TEXT, TEXT2, GRID, MUTED = "#191919", "#666666", "#e6e6e6", "#bdbdbd"
SEQ = LinearSegmentedColormap.from_list(
    "blue_seq", ["#cce3fd", "#84b9f3", "#338ced", "#2370cd", "#0f4a96", "#0e3d7e"]
)
DIV = LinearSegmentedColormap.from_list("div", ["#ec4647", "#efefef", "#257de0"])
REGION_COLOR = {"North/East/Central": BLUE, "Westside": ORANGE, "Southside": AQUA}

plt.rcParams.update(
    {
        "font.family": "DejaVu Sans",
        "font.size": 10,
        "text.color": TEXT,
        "axes.labelcolor": TEXT2,
        "axes.edgecolor": MUTED,
        "axes.linewidth": 0.8,
        "xtick.color": TEXT2,
        "ytick.color": TEXT2,
        "axes.grid": True,
        "grid.color": GRID,
        "grid.linewidth": 0.6,
        "axes.axisbelow": True,
        "axes.spines.top": False,
        "axes.spines.right": False,
        "axes.titleweight": "bold",
        "axes.titlesize": 11.5,
        "axes.titlelocation": "left",
        "legend.frameon": False,
        "figure.dpi": 100,
        "savefig.dpi": 200,
        "savefig.bbox": "tight",
    }
)


def save(fig, name):
    fig.savefig(FIG / name, facecolor="white")
    plt.close(fig)


# 1. Architecture diagram ------------------------------------------------------
import textwrap  # noqa: E402

fig, ax = plt.subplots(figsize=(13, 5.2))
ax.set_xlim(0, 13.2)
ax.set_ylim(0, 4.6)
ax.axis("off")
stages = [
    (
        "Data sources",
        [
            "MARTA GTFS (Aug 2026)",
            "OSM pharmacies (Overpass)",
            "OSM walk network (osmnx)",
            "ARC ACS 2024 NSA layers",
        ],
        "#eef5fe",
    ),
    (
        "Ingestion &\ncleaning",
        ["collect_data.py", "analyze_pharmacies.py", "dedupe, re-tag, cache"],
        "#eef5fe",
    ),
    (
        "Network\nmodeling",
        [
            "walk Dijkstra (multi-source)",
            "bus/rail graphs, ≤2 transfers",
            "every street intersection as an origin",
        ],
        "#eef5fe",
    ),
    (
        "Data quality\nchecks",
        [
            "race shares sum ≈100",
            "missing/suppressed ACS",
            "path spot-checks (verify_paths)",
        ],
        "#fff3ec",
    ),
    (
        "Analytical\ndataset",
        ["103 NSAs → 25 NPUs", "access kept separate from vulnerability"],
        "#eef5fe",
    ),
    (
        "Index, stats\n& evaluation",
        [
            "access index (EW + PCA)",
            "Spearman, OLS-HC3",
            "sensitivity, clusters",
            "frequency scenario",
        ],
        "#eef5fe",
    ),
    ("Outputs", ["Streamlit dashboard", "report & slides", "CSV tables"], "#e8f8f4"),
]
w, gap = 1.66, 0.22
for i, (title, items, col) in enumerate(stages):
    x = 0.1 + i * (w + gap)
    ax.add_patch(
        FancyBboxPatch(
            (x, 0.35),
            w,
            3.6,
            boxstyle="round,pad=0.02,rounding_size=0.08",
            fc=col,
            ec=MUTED,
            lw=0.8,
        )
    )
    ax.text(
        x + w / 2, 3.62, title, ha="center", va="center", fontsize=9.5, weight="bold"
    )
    for j, it in enumerate(items):
        ax.text(
            x + w / 2,
            2.85 - j * 0.66,
            textwrap.fill(it, 19),
            ha="center",
            va="center",
            fontsize=7.8,
            color=TEXT2,
            linespacing=1.15,
        )
    if i < len(stages) - 1:
        ax.annotate(
            "",
            xy=(x + w + gap - 0.02, 2.15),
            xytext=(x + w + 0.02, 2.15),
            arrowprops=dict(arrowstyle="-|>", color=TEXT2, lw=1),
        )
ax.text(0.1, 4.35, "Implemented end-to-end workflow", fontsize=12, weight="bold")
ax.text(0.1, 0.08, "Orange stage = data-quality checks", fontsize=8, color=TEXT2)
save(fig, "fig01_architecture.png")

# 2. Distance distributions by region (small multiples) -------------------------
fig, axes = plt.subplots(1, 3, figsize=(11, 3.6), sharey=True)
order = ["North/East/Central", "Westside", "Southside"]
for ax, (col, lab) in zip(
    axes,
    [
        ("walk_avg_mi", "Walking"),
        ("bus_avg_mi", "Bus trip"),
        ("rail_avg_mi", "Rail trip"),
    ],
):
    for k, reg in enumerate(order):
        v = pop.loc[pop.region == reg, col]
        ax.boxplot(
            v,
            positions=[k],
            widths=0.5,
            vert=True,
            patch_artist=True,
            boxprops=dict(fc="white", ec=REGION_COLOR[reg], lw=1.4),
            medianprops=dict(color=REGION_COLOR[reg], lw=2),
            whiskerprops=dict(color=MUTED),
            capprops=dict(color=MUTED),
            flierprops=dict(marker="o", ms=3, mec=MUTED),
        )
        jitter = np.random.default_rng(k).uniform(-0.12, 0.12, len(v))
        ax.scatter(k + jitter, v, s=9, color=REGION_COLOR[reg], alpha=0.55, lw=0)
    ax.set_xticks(
        range(3), ["North/East/\nCentral", "Westside", "Southside"], fontsize=8.5
    )
    ax.set_title(lab)
    ax.grid(axis="x", visible=False)
axes[0].set_ylabel(
    "Avg. distance to nearest pharmacy (mi)\nacross all intersections in the NSA"
)
fig.suptitle(
    "Distance to the nearest pharmacy, by part of the city (one dot per NSA)",
    x=0.01,
    ha="left",
    weight="bold",
    fontsize=12,
    y=1.04,
)
save(fig, "fig02_distance_by_region.png")

# 3. Bus-stop walking distance histogram ----------------------------------------
fig, ax = plt.subplots(figsize=(8, 3.6))
bins = np.arange(0, 4.01, 0.125)
ax.hist(stops.walk_mi, bins=bins, color=BLUE, ec="white", lw=1)
for x, lab in [(0.5, "10-min walk"), (1.0, "20-min walk")]:
    ax.axvline(x, color=TEXT2, ls="--", lw=1)
    ax.text(x + 0.04, ax.get_ylim()[1] * 0.92, lab, fontsize=8.5, color=TEXT2)
ax.set_xlabel("Street-network walking distance from bus stop to nearest pharmacy (mi)")
ax.set_ylabel("Bus stops")
ax.set_title(
    f"Only {S['pct_stops_within_half_mile']:.0f}% of the city's {S['n_stops_in_city']:,} "
    f"bus stops are within a 10-minute walk of a pharmacy"
)
save(fig, "fig03_stop_walk_hist.png")

# 4. Map: stops (subset with coordinates) + pharmacies --------------------------
g = json.loads((RAW / "marta_stops_with_demographic_geoids.geojson").read_text())
sc = pd.DataFrame(
    [
        (int(f["properties"]["stop_id"]), *f["geometry"]["coordinates"][:2])
        for f in g["features"]
        if f["geometry"]
    ],
    columns=["stop_id", "lon", "lat"],
)
m = sc.merge(stops[["stop_id", "walk_mi"]], on="stop_id", how="left")
fig, ax = plt.subplots(figsize=(7.6, 7.6))
ext = m[(m.lon > -84.56) & (m.lon < -84.27) & (m.lat > 33.63) & (m.lat < 33.89)]
ax.scatter(
    ext.loc[ext.walk_mi.isna(), "lon"],
    ext.loc[ext.walk_mi.isna(), "lat"],
    s=5,
    color="#d9d9d9",
    lw=0,
    label="Stop outside city NSAs",
)
inn = ext[ext.walk_mi.notna()].sort_values("walk_mi")
sca = ax.scatter(
    inn.lon,
    inn.lat,
    c=inn.walk_mi,
    cmap=SEQ,
    vmin=0,
    vmax=3.5,
    s=13,
    lw=0.3,
    edgecolors="white",
)
phs = ph[(ph.lon > -84.56) & (ph.lon < -84.27) & (ph.lat > 33.63) & (ph.lat < 33.89)]
rite = phs.brand == "rite aid"
ax.scatter(
    phs.loc[~rite, "lon"],
    phs.loc[~rite, "lat"],
    marker="P",
    s=55,
    color=ORANGE,
    ec="white",
    lw=0.6,
    label="Pharmacy (OSM)",
    zorder=5,
)
ax.scatter(
    phs.loc[rite, "lon"],
    phs.loc[rite, "lat"],
    marker="X",
    s=55,
    color=TEXT2,
    ec="white",
    lw=0.6,
    label="Rite Aid (closed 2025)",
    zorder=5,
)
ax.scatter(
    [-84.3916],
    [33.7539],
    marker="*",
    s=180,
    color=TEXT,
    ec="white",
    zorder=6,
    label="Downtown (Five Points)",
)
cb = fig.colorbar(sca, ax=ax, shrink=0.6, pad=0.02)
cb.set_label("Walk from stop to nearest pharmacy (mi)", color=TEXT2)
cb.outline.set_visible(False)
ax.set_aspect(1 / np.cos(np.radians(33.75)))
ax.set_xlabel("Longitude")
ax.set_ylabel("Latitude")
ax.legend(loc="lower left", fontsize=8, markerscale=1)
ax.set_title("Bus stops shaded by walking distance to the nearest pharmacy")
ax.text(
    0,
    -0.1,
    f"Stops shown: the {S['arcgis_stop_records']:,} records the ArcGIS MARTA_Stops "
    "endpoint returned (record cap); all 2,514 city stops are in the analysis.",
    transform=ax.transAxes,
    fontsize=7.5,
    color=TEXT2,
)
save(fig, "fig04_map_stops_pharmacies.png")

# 5. NPU index bar chart -------------------------------------------------------
d = npu.sort_values("access_index")
fig, ax = plt.subplots(figsize=(8, 7))
cols = [REGION_COLOR[r] for r in d.region]
ax.barh(d.npu_label, d.access_index, color=cols, height=0.72)
cw = S["npu_citywide_access_popw"]
ax.axvline(cw, color=TEXT, lw=1, ls="--")
ax.text(
    cw + 1,
    len(d) - 0.35,
    f"Citywide (pop.-weighted) {cw:.0f}",
    fontsize=8.5,
    color=TEXT,
)
for y, v in zip(range(len(d)), d.access_index):
    ax.text(v + 0.8, y, f"{v:.0f}", va="center", fontsize=7.5, color=TEXT2)
ax.set_xlabel("Pharmacy Transit Accessibility Index (0 = lowest NSA, 100 = highest)")
ax.set_xlim(0, 100)
ax.set_ylim(-0.7, len(d) + 0.3)
ax.grid(axis="y", visible=False)
handles = [plt.Rectangle((0, 0), 1, 1, color=c) for c in REGION_COLOR.values()]
ax.legend(handles, REGION_COLOR.keys(), loc="lower right", fontsize=8.5)
ax.set_title("Population-weighted accessibility index by NPU")
save(fig, "fig05_npu_index.png")

# 6. Scatter: index vs income, by majority-Black ---------------------------------
fig, ax = plt.subplots(figsize=(8, 4.8))
dd = pop.dropna(subset=["med_hh_income_2024"])
mb = dd.pct_nh_black_2024 > 50
for mask, col, lab in [
    (~mb, BLUE, "Not majority-Black"),
    (mb, ORANGE, "Majority-Black NSA"),
]:
    ax.scatter(
        dd.loc[mask, "med_hh_income_2024"] / 1000,
        dd.loc[mask, "access_index"],
        s=10 + dd.loc[mask, "tot_pop_2024"] / 250,
        color=col,
        alpha=0.8,
        ec="white",
        lw=0.6,
        label=lab,
    )
x = np.log(dd.med_hh_income_2024)
b = np.polyfit(x, dd.access_index, 1)
xs = np.linspace(x.min(), x.max(), 100)
ax.plot(np.exp(xs) / 1000, np.polyval(b, xs), color=TEXT, lw=1.5)
ax.set_xscale("log")
ax.set_xticks([30, 50, 75, 100, 150], ["$30k", "$50k", "$75k", "$100k", "$150k"])
ax.xaxis.set_minor_formatter(matplotlib.ticker.NullFormatter())
ax.set_xlabel("Median household income, ACS 2024 (log scale)")
ax.set_ylabel("Accessibility index")
r = S["correlations"]["med_hh_income_2024"]
ax.set_title(
    f"Lower-income NSAs tend to have lower access (Spearman ρ = {r['spearman']:.2f})"
)
ax.legend(loc="lower right", fontsize=8.5)
ax.text(
    1,
    -0.16,
    "Dot size ∝ population. Line: least-squares fit on log income.",
    transform=ax.transAxes,
    ha="right",
    fontsize=7.5,
    color=TEXT2,
)
save(fig, "fig06_index_vs_income.png")

# 7. Composition of each access quintile ----------------------------------------
tt = pd.read_csv(PROC / "access_tier_summary.csv")
tt["other"] = tt["pop"] - tt[["black", "white", "hisp"]].sum(axis=1)
shares = tt[["black", "white", "hisp", "other"]].div(tt["pop"], axis=0) * 100
fig, ax = plt.subplots(figsize=(8.5, 3.8))
left = np.zeros(len(tt))
labs = {
    "black": "Black",
    "white": "White",
    "hisp": "Hispanic",
    "other": "Asian & other",
}
for c, col in zip(["black", "white", "hisp", "other"], [BLUE, ORANGE, AQUA, YELLOW]):
    ax.barh(
        tt.access_tier,
        shares[c],
        left=left,
        color=col,
        ec="white",
        lw=2,
        label=labs[c],
        height=0.66,
    )
    for y, (l_, v) in enumerate(zip(left, shares[c])):
        if v > 7:
            ax.text(
                l_ + v / 2,
                y,
                f"{v:.0f}%",
                ha="center",
                va="center",
                fontsize=8,
                color="white" if c == "black" else TEXT,
            )
    left += shares[c].to_numpy()
ax.invert_yaxis()
ax.set_xlim(0, 100)
ax.set_xlabel("Share of residents (%)")
ax.grid(axis="y", visible=False)
ax.legend(ncol=4, loc="upper center", bbox_to_anchor=(0.5, -0.2), fontsize=8.5)
ax.set_title("Who lives in each accessibility quintile (NSAs grouped by index)")
save(fig, "fig07_quintile_composition.png")

# 8. Correlation heatmap -------------------------------------------------------
rows = {
    "access_index": "Access index",
    "walk_avg_mi": "Avg. walk (mi)",
    "bus_avg_mi": "Avg. bus trip (mi)",
    "rail_avg_mi": "Avg. rail trip (mi)",
    "pct_stops_10min": "% stops ≤10-min walk",
}
colsv = {
    "med_hh_income_2024": "Median\nincome",
    "per_capita_income_2024": "Per-capita\nincome",
    "pct_hh_income_under_35k_2024": "% HH\n<$35k",
    "pct_nh_black_2024": "% Black",
    "pct_nh_white_2024": "% White",
    "pct_hispanic_2024": "% Hispanic",
    "dist_downtown_mi": "Dist. to\ndowntown",
}
M = np.array(
    [
        [pop[[r_, c_]].dropna().corr(method="spearman").iloc[0, 1] for c_ in colsv]
        for r_ in rows
    ]
)
fig, ax = plt.subplots(figsize=(8.5, 3.9))
im = ax.imshow(M, cmap=DIV, vmin=-0.8, vmax=0.8, aspect="auto")
ax.set_xticks(range(len(colsv)), colsv.values(), fontsize=8.5)
ax.set_yticks(range(len(rows)), rows.values(), fontsize=8.5)
ax.grid(False)
for i in range(M.shape[0]):
    for j in range(M.shape[1]):
        ax.text(
            j, i, f"{M[i, j]:.2f}", ha="center", va="center", fontsize=8.5, color=TEXT
        )
cb = fig.colorbar(im, ax=ax, shrink=0.85)
cb.set_label("Spearman ρ", color=TEXT2)
cb.outline.set_visible(False)
ax.set_title("Access measures vs. vulnerability profile (NSA level, n = 102)")
for s in ax.spines.values():
    s.set_visible(False)
save(fig, "fig08_correlation_heatmap.png")

# 9. Sensitivity ---------------------------------------------------------------
sens = S["sensitivity"]
fig, axes = plt.subplots(
    1, 2, figsize=(11.5, 3.8), gridspec_kw={"width_ratios": [1, 1.15], "wspace": 0.45}
)
ax = axes[0]
ax.hist(S["random_rho_draws"], bins=30, color=BLUE, ec="white", lw=1)
ax.axvline(sens["random_weights"]["spearman_median"], color=TEXT, ls="--", lw=1)
ax.set_xlabel("Spearman ρ with equal-weight ranking")
ax.set_ylabel("Random weight sets (of 1,000)")
ax.set_title("Rank agreement under random weights")
ax = axes[1]
variants = [
    ("PCA weights", "pca"),
    ("Drop walk", "drop_walk_avg_mi"),
    ("Drop bus", "drop_bus_avg_mi"),
    ("Drop rail", "drop_rail_avg_mi"),
    ("Drop stop share", "drop_pct_stops_10min"),
    ("Centroid model", "centroid_model"),
]
vals = [sens[k]["bottom10_overlap"] for _, k in variants]
ax.barh([v[0] for v in variants], vals, color=[BLUE] * 5 + [ORANGE], height=0.62)
for y, v in enumerate(vals):
    ax.text(v + 0.15, y, f"{v}/10", va="center", fontsize=8.5, color=TEXT2)
ax.set_xlim(0, 11)
ax.invert_yaxis()
ax.grid(axis="y", visible=False)
ax.set_xlabel("Lowest-10 NSAs shared with baseline index")
ax.set_title("Stability of the lowest-access group")
save(fig, "fig09_sensitivity.png")

# 10. Centroid vs multi-origin ---------------------------------------------------
fig, ax = plt.subplots(figsize=(6.6, 5))
ax.scatter(
    nsa.access_index_centroid,
    nsa.access_index,
    s=16 + nsa.walk_spread_mi * 18,
    color=BLUE,
    alpha=0.7,
    ec="white",
    lw=0.6,
)
ax.plot([0, 100], [0, 100], color=MUTED, ls="--", lw=1)
ax.set_xlabel("Index from single representative point (centroid model)")
ax.set_ylabel("Index from all intersections (multi-origin)")
ax.set_title(
    f"Centroid vs. multi-origin index (ρ = {sens['centroid_model']['spearman']:.2f})"
)
ax.text(
    0,
    -0.17,
    "Dot size ∝ within-NSA spread (worst − best walking distance).",
    transform=ax.transAxes,
    fontsize=7.5,
    color=TEXT2,
)
save(fig, "fig10_centroid_vs_multiorigin.png")

# 11. Cluster selection ---------------------------------------------------------
ks = sorted(int(k) for k in S["cluster_silhouette"])
fig, ax = plt.subplots(figsize=(6.4, 3.6))
ax.plot(
    ks,
    [S["cluster_silhouette"][str(k)] for k in ks],
    "-o",
    color=BLUE,
    lw=2,
    ms=7,
    mec="white",
    label="Silhouette",
)
ax.plot(
    ks,
    [S["cluster_bootstrap_ari"][str(k)] for k in ks],
    "-o",
    color=ORANGE,
    lw=2,
    ms=7,
    mec="white",
    label="Bootstrap stability (ARI)",
)
ax.axvline(S["cluster_best_k"], color=MUTED, ls="--", lw=1)
ax.set_xticks(ks)
ax.set_xlabel("Number of clusters (k)")
ax.set_ylim(0, 1)
ax.legend(loc="lower left", fontsize=8.5)
ax.set_title(f"Choosing k: k = {S['cluster_best_k']} is near-best and most stable")
save(fig, "fig11_cluster_selection.png")

# 12. Scenario dumbbell ---------------------------------------------------------
t = nsa[nsa.scenario_target & (nsa.tot_pop_2024 > 0)].sort_values("bus_trip_min_base")
fig, ax = plt.subplots(figsize=(8.5, 6.6))
y = np.arange(len(t))
ax.hlines(y, t.bus_trip_min_scenario, t.bus_trip_min_base, color=MUTED, lw=2)
ax.scatter(
    t.bus_trip_min_base,
    y,
    color=ORANGE,
    s=40,
    zorder=3,
    ec="white",
    label="Baseline (30-min headway)",
)
ax.scatter(
    t.bus_trip_min_scenario,
    y,
    color=BLUE,
    s=40,
    zorder=3,
    ec="white",
    label="Scenario (15-min headway)",
)
for thr in (30, 45, 60):
    ax.axvline(thr, color=TEXT2, ls=":", lw=1)
    ax.text(thr + 0.5, len(t) - 0.2, f"{thr} min", fontsize=8, color=TEXT2)
ax.set_yticks(y, t.nsa_name, fontsize=7.5)
ax.grid(axis="y", visible=False)
ax.set_xlabel("Modeled door-to-door bus trip to nearest pharmacy (minutes)")
ax.legend(loc="lower right", fontsize=8.5)
ax.set_title("Doubling bus frequency in the lowest-access quartile of NSAs")
save(fig, "fig12_scenario.png")

# 13. Regression diagnostics ----------------------------------------------------
rf = pd.read_csv(PROC / "regression_m2_fitted.csv")
fig, axes = plt.subplots(1, 2, figsize=(10, 3.6))
axes[0].scatter(
    rf.m2_fitted, rf.m2_resid, s=14, color=BLUE, alpha=0.75, ec="white", lw=0.5
)
axes[0].axhline(0, color=TEXT2, lw=1)
axes[0].set_xlabel("Fitted index")
axes[0].set_ylabel("Residual")
axes[0].set_title("Residuals vs. fitted (Model 2)")
q = np.sort(rf.m2_resid)
from scipy import stats as st  # noqa: E402

th = st.norm.ppf((np.arange(1, len(q) + 1) - 0.5) / len(q)) * q.std()
axes[1].scatter(th, q, s=14, color=BLUE, alpha=0.75, ec="white", lw=0.5)
axes[1].plot([th.min(), th.max()], [th.min(), th.max()], color=TEXT2, lw=1)
axes[1].set_xlabel("Theoretical normal quantile")
axes[1].set_ylabel("Residual quantile")
axes[1].set_title("Normal Q–Q plot")
save(fig, "fig13_regression_diagnostics.png")

# 14. Within-NSA variation (best/avg/worst) for the 15 lowest-access NSAs -------
lo = nsa.nsmallest(15, "access_index").sort_values("walk_avg_mi")
fig, ax = plt.subplots(figsize=(8, 5))
yy = np.arange(len(lo))
ax.hlines(yy, lo.walk_best_mi, lo.walk_worst_mi, color=MUTED, lw=3)
ax.scatter(
    lo.walk_best_mi,
    yy,
    color=AQUA,
    s=36,
    zorder=3,
    ec="white",
    label="Best intersection",
)
ax.scatter(lo.walk_avg_mi, yy, color=BLUE, s=46, zorder=3, ec="white", label="Average")
ax.scatter(
    lo.walk_worst_mi,
    yy,
    color=ORANGE,
    s=36,
    zorder=3,
    ec="white",
    label="Worst intersection",
)
ax.axvline(1.0, color=TEXT2, ls=":", lw=1)
ax.set_yticks(yy, lo.nsa_name, fontsize=8)
ax.grid(axis="y", visible=False)
ax.set_xlabel("Walking distance to nearest pharmacy (mi)")
ax.legend(loc="lower right", fontsize=8.5)
ax.set_title("Within-NSA range of walking distance, 15 lowest-access NSAs")
save(fig, "fig14_within_nsa_range.png")

print("figures:", sorted(p.name for p in FIG.glob("*.png")))
