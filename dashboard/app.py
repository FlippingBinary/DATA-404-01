"""Atlanta Pharmacy Transit Accessibility dashboard (Streamlit).

Run from the repository root, after `python src/build_index.py`:
    streamlit run dashboard/app.py
"""

import json
from pathlib import Path

import numpy as np
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent


def find(name: str) -> Path:
    """Locate a data file: project layout (data/processed, data/raw, results)
    or flat, next to app.py (e.g. a GitHub repo with all files in one place)."""
    for folder in (
        ROOT / "data" / "processed",
        ROOT / "data" / "raw",
        ROOT / "results",
        HERE,
        HERE / "data",
        Path.cwd(),
    ):
        if (folder / name).exists():
            return folder / name
    raise FileNotFoundError(f"{name} not found next to app.py or in data/ folders")


BLUE, ORANGE, AQUA = "#257de0", "#f47230", "#00b894"
REGION_COLOR = {"North/East/Central": BLUE, "Westside": ORANGE, "Southside": AQUA}
COMPONENTS = {
    "walk_avg_mi": ("Walking distance (avg. of all intersections)", False),
    "bus_avg_mi": ("Bus-trip distance (avg. of all intersections)", False),
    "rail_avg_mi": ("Rail-trip distance (avg. of all intersections)", False),
    "pct_stops_10min": ("% of bus stops within a 10-min walk of a pharmacy", True),
}

st.set_page_config(page_title="Atlanta Pharmacy Transit Access", layout="wide")

# ---- keep captions/labels readable in BOTH themes ------------------------
# Streamlit dims captions and shrinks some labels; force full opacity and a
# scannable weight, but let colors follow the app theme (light and dark).
st.markdown(
    """
<style>
  [data-testid="stCaptionContainer"], [data-testid="stCaptionContainer"] p,
  .stCaption, small { opacity: 1 !important; }
  [data-testid="stMetricLabel"], [data-testid="stMetricLabel"] p {
      font-weight: 600 !important; opacity: 1 !important; }
  [data-testid="stWidgetLabel"], [data-testid="stWidgetLabel"] p {
      font-weight: 600 !important; opacity: 1 !important; }
  .stTabs [data-baseweb="tab"] p { font-weight: 600 !important;
      font-size: 1.05rem !important; }
  [data-testid="stTickBarMin"], [data-testid="stTickBarMax"],
  [data-testid="stThumbValue"] { font-weight: 600 !important; }
</style>
""",
    unsafe_allow_html=True,
)

# active theme type, inferred by Streamlit from the page background
# (may briefly report the wrong value while the page is still loading)
dark_mode = getattr(st.context.theme, "type", "light") == "dark"


@st.cache_data
def load():
    nsa = pd.read_csv(find("nsa_analysis.csv"))
    ph = pd.read_csv(find("pharmacies_clean.csv"))
    stops = pd.read_csv(find("bus_stop_pharmacy_walk.csv"))
    g = json.loads(
        find("marta_stops_with_demographic_geoids.geojson").read_text(encoding="utf-8")
    )
    sc = pd.DataFrame(
        [
            (int(f["properties"]["stop_id"]), *f["geometry"]["coordinates"][:2])
            for f in g["features"]
            if f["geometry"]
        ],
        columns=["stop_id", "lon", "lat"],
    )
    stops_xy = sc.merge(stops, on="stop_id", how="inner")
    stats_ = json.loads(find("stats.json").read_text(encoding="utf-8"))
    return nsa, ph, stops_xy, stats_


nsa, ph, stops_xy, S = load()

# ---------------------------------------------------------------- sidebar
st.sidebar.header("Index weights")
st.sidebar.caption(
    "The published index uses equal weights. Move the sliders to see how "
    "much the rankings depend on that choice."
)
weights = {
    c: st.sidebar.slider(lab, 0.0, 1.0, 0.25, 0.05, key=c)
    for c, (lab, _) in COMPONENTS.items()
}
st.sidebar.header("Bus-trip scenario")
headway = st.sidebar.select_slider(
    "Baseline bus headway (min)", [15, 20, 30, 45, 60], 30
)
speed = st.sidebar.slider("Average bus speed (mph)", 8, 18, 12)
improve = st.sidebar.slider(
    "Frequency multiplier in lowest-access NSAs", 1.0, 4.0, 2.0, 0.5
)
target_q = st.sidebar.slider(
    "Target the lowest-access share of NSAs", 0.1, 0.5, 0.25, 0.05
)
threshold = st.sidebar.select_slider("Trip-time threshold (min)", [20, 30, 45, 60], 30)
regions = st.sidebar.multiselect("Regions", list(REGION_COLOR), list(REGION_COLOR))

# ---------------------------------------------------------------- recompute index
w = np.array(list(weights.values()))
if w.sum() == 0:
    st.sidebar.error("Give at least one component a weight above 0.")
    w = np.ones(len(w))
w = w / w.sum()
z = pd.DataFrame(
    {
        c: ((nsa[c] - nsa[c].mean()) / nsa[c].std(ddof=0)) * (1 if hib else -1)
        for c, (_, hib) in COMPONENTS.items()
    }
)
raw = z.to_numpy() @ w
nsa["index_user"] = 100 * (raw - raw.min()) / (raw.max() - raw.min())
nsa["rank_change"] = nsa.access_index.rank() - nsa.index_user.rank()

boardings = np.where(nsa.bus_ride_mi > 0, nsa.bus_transfers.fillna(0) + 1, 0)
base = 60 * nsa.bus_walk_mi / 3 + 60 * nsa.bus_ride_mi / speed + boardings * headway / 2
target = nsa.index_user <= nsa.index_user.quantile(target_q)
scen = np.where(
    target,
    60 * nsa.bus_walk_mi / 3
    + 60 * nsa.bus_ride_mi / speed
    + boardings * (headway / improve) / 2,
    base,
)
nsa["trip_base"], nsa["trip_scen"], nsa["target"] = base, scen, target

view = nsa[nsa.region.isin(regions) & (nsa.tot_pop_2024 > 0)]

# ---------------------------------------------------------------- header
st.title("Pharmacy transit accessibility in Atlanta")
st.caption(
    "103 Neighborhood Statistical Areas (NSAs) in 25 NPUs · MARTA GTFS scheduled "
    "service · OpenStreetMap pharmacies and walk network · ACS 2024 (2020–2024) "
    "estimates. Modeled potential access, not observed travel or health outcomes."
)

pw = lambda d, c: np.average(d[c], weights=d.tot_pop_2024)  # noqa: E731
c1, c2, c3, c4 = st.columns(4)
c1.metric("Residents in view", f"{int(view.tot_pop_2024.sum()):,}")
c2.metric(
    "Avg. walk to nearest pharmacy",
    f"{pw(view, 'walk_avg_mi'):.2f} mi",
    help="Population-weighted mean of each NSA's average over all intersections",
)
c3.metric(
    "Bus stops within 10-min walk",
    f"{S['pct_stops_within_half_mile']:.0f}%",
    help="Citywide share of the 2,514 city bus stops",
)
within_b = (
    view.tot_pop_2024[view.trip_base <= threshold].sum() / view.tot_pop_2024.sum()
)
within_s = (
    view.tot_pop_2024[view.trip_scen <= threshold].sum() / view.tot_pop_2024.sum()
)
c4.metric(
    f"Residents with ≤{threshold}-min bus trip",
    f"{within_s:.0%}",
    delta=f"{(within_s - within_b) * 100:+.1f} pts vs. baseline",
)

tab1, tab2, tab3, tab4, tab5 = st.tabs(
    ["NPU overview", "Neighborhood explorer", "Equity", "Scenario", "Map & data notes"]
)

with tab1:
    npu = (
        nsa[nsa.tot_pop_2024 > 0]
        .groupby("npu")
        .apply(
            lambda g: pd.Series(
                {
                    "index": np.average(g.index_user, weights=g.tot_pop_2024),
                    "population": g.tot_pop_2024.sum(),
                    "region": g.region.iloc[0],
                }
            ),
            include_groups=False,
        )
        .reset_index()
    )
    npu = npu[npu.region.isin(regions)].sort_values("index")
    npu["NPU"] = "NPU " + npu.npu
    fig = px.bar(
        npu,
        x="index",
        y="NPU",
        color="region",
        orientation="h",
        color_discrete_map=REGION_COLOR,
        hover_data={"population": ":,"},
        labels={"index": "Accessibility index (pop.-weighted)", "NPU": ""},
    )
    fig.update_yaxes(categoryorder="array", categoryarray=list(npu.NPU))
    fig.update_layout(height=640, legend_title_text="", bargap=0.25)
    st.plotly_chart(fig, use_container_width=True)
    st.caption("Population-weighted average of NSA index values within each NPU.")

with tab2:
    left, right = st.columns([1, 1])
    with left:
        st.subheader("Lowest-access NSAs (current weights)")
        cols = [
            "nsa_name",
            "index_user",
            "access_index",
            "walk_avg_mi",
            "bus_avg_mi",
            "rail_avg_mi",
            "pct_stops_10min",
            "pharmacy_count",
            "tot_pop_2024",
        ]
        st.dataframe(
            view.nsmallest(15, "index_user")[cols].round(2),
            hide_index=True,
            use_container_width=True,
        )
    with right:
        pick = st.selectbox("Inspect an NSA", sorted(view.nsa_name))
        r = nsa[nsa.nsa_name == pick].iloc[0]
        st.markdown(
            f"**{pick}** · NPU {r.npu} · {r.region} · {int(r.tot_pop_2024):,} residents"
        )
        st.markdown(
            f"- Index: **{r.index_user:.0f}** (published equal-weight: {r.access_index:.0f})\n"
            f"- Walking distance to nearest pharmacy: best {r.walk_best_mi:.2f} mi · "
            f"average {r.walk_avg_mi:.2f} mi · worst {r.walk_worst_mi:.2f} mi\n"
            f"- Bus-trip distance (average over intersections): {r.bus_avg_mi:.2f} mi\n"
            f"- Modeled bus trip to nearest pharmacy: {r.trip_base:.0f} min baseline → "
            f"{r.trip_scen:.0f} min scenario\n"
            f"- Pharmacies inside the NSA: {int(r.pharmacy_count)}\n"
            f"- Median household income: "
            f"{'suppressed' if pd.isna(r.med_hh_income_2024) else f'${r.med_hh_income_2024:,.0f}'}"
            f" · Black {r.pct_nh_black_2024:.0f}% · White {r.pct_nh_white_2024:.0f}% · "
            f"Hispanic {r.pct_hispanic_2024:.0f}%"
        )
        rng = go.Figure()
        rng.add_trace(
            go.Scatter(
                x=[r.walk_best_mi, r.walk_worst_mi],
                y=[pick, pick],
                mode="lines",
                line=dict(color="#bdbdbd", width=6),
                showlegend=False,
                hoverinfo="skip",
            )
        )
        for val, nm, col in [
            (r.walk_best_mi, "Best", AQUA),
            (r.walk_avg_mi, "Average", BLUE),
            (r.walk_worst_mi, "Worst", ORANGE),
        ]:
            rng.add_trace(
                go.Scatter(
                    x=[val],
                    y=[pick],
                    mode="markers",
                    name=nm,
                    marker=dict(size=13, color=col),
                )
            )
        rng.update_layout(
            height=170, xaxis_title="Walking distance (mi)", margin=dict(t=10, b=40)
        )
        st.plotly_chart(rng, use_container_width=True)

with tab3:
    v = view.dropna(subset=["med_hh_income_2024"]).copy()
    v["group"] = np.where(
        v.pct_nh_black_2024 > 50, "Majority-Black NSA", "Not majority-Black"
    )
    fig = px.scatter(
        v,
        x="med_hh_income_2024",
        y="index_user",
        size="tot_pop_2024",
        color="group",
        log_x=True,
        hover_name="nsa_name",
        color_discrete_map={"Majority-Black NSA": ORANGE, "Not majority-Black": BLUE},
        labels={
            "med_hh_income_2024": "Median household income (log)",
            "index_user": "Accessibility index",
        },
    )
    fig.update_layout(legend_title_text="", height=480)
    st.plotly_chart(fig, use_container_width=True)
    rho = v[["index_user", "med_hh_income_2024"]].corr(method="spearman").iloc[0, 1]
    rho_b = view[["index_user", "pct_nh_black_2024"]].corr(method="spearman").iloc[0, 1]
    st.markdown(
        f"Spearman ρ with median income **{rho:.2f}**; with % Black **{rho_b:.2f}** "
        f"(NSAs in view, current weights). Correlation describes a pattern; it "
        f"does not establish cause."
    )

with tab4:
    t = view[view.target].sort_values("trip_base")
    fig = go.Figure()
    for _, rr in t.iterrows():
        fig.add_trace(
            go.Scatter(
                x=[rr.trip_scen, rr.trip_base],
                y=[rr.nsa_name] * 2,
                mode="lines",
                line=dict(color="#bdbdbd", width=3),
                showlegend=False,
                hoverinfo="skip",
            )
        )
    fig.add_trace(
        go.Scatter(
            x=t.trip_base,
            y=t.nsa_name,
            mode="markers",
            name="Baseline",
            marker=dict(color=ORANGE, size=10),
        )
    )
    fig.add_trace(
        go.Scatter(
            x=t.trip_scen,
            y=t.nsa_name,
            mode="markers",
            name="Scenario",
            marker=dict(color=BLUE, size=10),
        )
    )
    fig.add_vline(x=threshold, line_dash="dot")
    fig.update_layout(
        height=max(400, 22 * len(t)), xaxis_title="Modeled bus trip (min)"
    )
    st.plotly_chart(fig, use_container_width=True)
    st.caption(
        "Trip = walk legs at 3 mph + ride at the chosen bus speed + half a headway "
        "of waiting per boarding, to the pharmacy nearest the NSA's representative "
        "point. Assumed headways stand in for GTFS frequencies; treat as illustrative."
    )

with tab5:
    # Plotly 6+ renamed the mapbox functions; support both old and new versions
    new_api = hasattr(px, "scatter_map")
    scatter_fn = px.scatter_map if new_api else px.scatter_mapbox
    trace_cls = go.Scattermap if new_api else go.Scattermapbox
    fig = scatter_fn(
        stops_xy,
        lat="lat",
        lon="lon",
        color="walk_mi",
        color_continuous_scale="Blues",
        range_color=(0, 3.5),
        hover_name="stop_name",
        zoom=10.5,
        height=600,
        labels={"walk_mi": "Walk to pharmacy (mi)"},
    )
    fig.add_trace(
        trace_cls(
            lat=ph.lat,
            lon=ph.lon,
            mode="markers",
            name="Pharmacy",
            marker=dict(size=10, color=ORANGE),
            text=ph.name,
        )
    )
    # light tiles are blinding on the dark theme; pick tiles to match
    map_style = "carto-darkmatter" if dark_mode else "open-street-map"
    if new_api:
        fig.update_layout(map_style=map_style, margin=dict(t=0, b=0, l=0, r=0))
    else:
        fig.update_layout(mapbox_style=map_style, margin=dict(t=0, b=0, l=0, r=0))
    # keep the "Pharmacy" legend and the color-bar title from overlapping
    fig.update_layout(
        legend=dict(orientation="h", yanchor="bottom", y=1.01, xanchor="left", x=0),
        coloraxis_colorbar=dict(
            title=dict(text="Walk to<br>pharmacy (mi)", side="top")
        ),
        margin=dict(t=40, b=0, l=0, r=0),
    )
    centre = dict(center=dict(lat=33.75, lon=-84.42), zoom=10.3)
    if new_api:
        fig.update_layout(map=centre)
    else:
        fig.update_layout(mapbox=centre)
    st.plotly_chart(fig, use_container_width=True)
    st.markdown(
        "- Map shows the city stops that have coordinates in the 2,000-record ArcGIS "
        "extract; the analysis uses all 2,514 city stops from GTFS.\n"
        f"- {S['n_pharmacies_clean']} pharmacies after removing {S['n_duplicates_removed']} "
        f"duplicate OSM features and {S['n_non_pharmacy_removed']} mis-tagged business. "
        f"{S['n_rite_aid_listed']} Rite Aid locations are still listed in OSM although the "
        "chain closed all stores in 2025.\n"
        "- ACS 2024 estimates are 5-year (2020–2024) averages with margins of error."
    )
    st.download_button(
        "Download NSA table (CSV)",
        nsa.to_csv(index=False),
        "nsa_analysis_with_user_weights.csv",
    )
