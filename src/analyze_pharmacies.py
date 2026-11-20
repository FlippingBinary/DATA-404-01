# /// script
# requires-python = ">=3.13"
# dependencies = [
#     "geopandas",
#     "networkx",
#     "requests",
# ]
# ///
"""Pharmacy access analysis for MARTA NSAs (Neighborhood Statistical Areas).

For every NSA polygon (ACS 2024 layer 16, City of Atlanta):
  1. Count pharmacies located within it (OpenStreetMap amenities).
  2. For NSAs with no pharmacy at all:
       - straight-line distance to the nearest pharmacy
       - shortest-path distance along the MARTA network to that same
         pharmacy, measured separately on the bus graph and the rail
         graph, using true along-route distances derived from GTFS
         shapes.txt (stops projected onto their trip's alignment),
         with at most MAX_TRANSFERS transfers. Without a transfer cap,
         chains of short walking hops between nearby stops degenerate
         into unrealistic "trips" (paths with a dozen transfers). A
         null distance means the mode cannot make the trip within the
         transfer budget at all.

Outputs (written to data/):
  - nsa_pharmacy_access.csv  one row per NSA with counts, distances, and
                             2024 ACS income levels (median household
                             income, per-capita income, low-income share)
  - pharmacies.geojson       the pharmacy points used

Caches (data/cache/, gitignored): Overpass raw response, GTFS feed.
"""

import json
import time
import zipfile
from pathlib import Path

import geopandas as gpd
import networkx as nx
import numpy as np
import pandas as pd
import requests
import shapely
from shapely.geometry import LineString

# -----------------------------
# Configuration
# -----------------------------

DATA_DIR = Path(__file__).resolve().parent.parent / "data"
CACHE_DIR = DATA_DIR / "cache"

NSA_QUERY_URL = (
    "https://services1.arcgis.com/"
    "Ug5xGQbHsD8zuZzM/arcgis/rest/services/"
    "ACS%202024%20Demographic%20RaceEth/FeatureServer/16/query"
    "?where=1%3D1"
    "&outFields=GEOID,Name,TotPop_e24,"
    "pHisp_e24,pNHWhite_e24,pNHBlack_e24,pNH_AmInd_e24,pNH_Asian_e24,"
    "pNH_PacIsl_e24,pNH_OthRace_e24,pNH_TwoRace_e24"
    "&f=geojson"
)

# Mutually exclusive race/ethnicity shares (0-100, from the same 2024 table
# as the population column; pNH_OthRace = "some other race alone", NOT the
# aggregated pNH_Other which double-counts AmInd and two-or-more).
RACE_COLUMNS = {
    "pHisp_e24": "pct_hispanic_2024",
    "pNHWhite_e24": "pct_nh_white_2024",
    "pNHBlack_e24": "pct_nh_black_2024",
    "pNH_AmInd_e24": "pct_nh_amind_2024",
    "pNH_Asian_e24": "pct_nh_asian_2024",
    "pNH_PacIsl_e24": "pct_nh_pacisl_2024",
    "pNH_OthRace_e24": "pct_nh_other_2024",
    "pNH_TwoRace_e24": "pct_nh_two_plus_2024",
}

# Layer 15 of the same service: Atlanta's 25 Neighborhood Planning Units.
NPU_QUERY_URL = (
    "https://services1.arcgis.com/"
    "Ug5xGQbHsD8zuZzM/arcgis/rest/services/"
    "ACS%202024%20Demographic%20RaceEth/FeatureServer/15/query"
    "?where=1%3D1"
    "&outFields=GEOID"
    "&f=geojson"
)

# Same publisher and 2024 vintage as the NSA polygons; layer 16 is the NSA
# geography. mMedHHInc = median household income, rPerCapitaInc = per capita
# income, pHHIncLt35k = share of households under $35k, TotalHH = households.
# _e24 suffix = estimate, _m24 = margin of error.
INCOME_QUERY_URL = (
    "https://services1.arcgis.com/"
    "Ug5xGQbHsD8zuZzM/arcgis/rest/services/"
    "ACS%202024%20Econ%20Income/FeatureServer/16/query"
    "?where=1%3D1"
    "&outFields=GEOID,TotalHH_e24,"
    "mMedHHInc_e24,mMedHHInc_m24,rPerCapitaInc_e24,pHHIncLt35k_e24"
    "&f=geojson"
)

INCOME_COLUMNS = {
    "TotalHH_e24": "total_households_2024",
    "mMedHHInc_e24": "med_hh_income_2024",
    "mMedHHInc_m24": "med_hh_income_moe_2024",
    "rPerCapitaInc_e24": "per_capita_income_2024",
    "pHHIncLt35k_e24": "pct_hh_income_under_35k_2024",
}

GTFS_ZIP_URL = "https://www.itsmarta.com/google_transit_feed/google_transit.zip"
GTFS_DIR = CACHE_DIR / "gtfs"

USER_AGENT = "DATA-404-01-analysis/1.0 (pharmacy access study; DATA 404 class project)"

# Metro-wide bounding box (south, west, north, east), padded ~10 km beyond
# the NSA extent so pharmacies just outside city limits are included.
PHARMACY_BBOX = "(33.58,-84.68,33.92,-84.18)"
OVERPASS_QUERY = f"""[out:json][timeout:120];
(
  nwr["amenity"="pharmacy"]{PHARMACY_BBOX};
  nwr["healthcare"="pharmacy"]{PHARMACY_BBOX};
  nwr["shop"="chemist"]{PHARMACY_BBOX};
);
out center tags;
"""

# Preferred order per each instance's usage policy: dresel (NA extract,
# 4-query limit) before private.coffee before the overloaded main instance.
OVERPASS_URLS = [
    "https://ovp.dresel.systems/api-na/interpreter",
    "https://overpass.private.coffee/api/interpreter",
    "https://overpass-api.de/api/interpreter",
]

CRS = "EPSG:26967"  # NAD83 / Georgia West (meters)
METERS_PER_MILE = 1609.344
WALK_RADIUS_M = 402.336  # quarter mile, straight line, endpoint access
TRANSFER_RADIUS_M = 402.336  # walking transfer between distinct stops (¼ mile);
# MARTA routes that intersect do not share stop ids, so transfers glue the
# network together -- riders routinely walk up to a quarter mile for them
MAX_TRANSFERS = 2  # realistic trip budget; null when no path fits

BUS_ROUTE_TYPES = {"3"}
RAIL_ROUTE_TYPES = {"0", "1", "2"}  # streetcar, heavy rail, etc.


# -----------------------------
# NSA polygons
# -----------------------------


def load_nsas() -> gpd.GeoDataFrame:
    nsas = gpd.read_file(NSA_QUERY_URL)
    nsas = nsas[["GEOID", "Name", "TotPop_e24", *RACE_COLUMNS, "geometry"]].rename(
        columns={"TotPop_e24": "tot_pop_2024", **RACE_COLUMNS}
    )
    print(f"Loaded {len(nsas)} NSA polygons")
    return nsas


def load_npus() -> gpd.GeoDataFrame:
    """Atlanta NPU polygons; GEOID format is e.g. 'NPUJ'."""
    npus = gpd.read_file(NPU_QUERY_URL)
    npus = npus[["GEOID", "geometry"]].copy()
    npus["npu"] = npus["GEOID"].str.removeprefix("NPU")
    # Drop GEOID so gpd.overlay does not rename colliding columns.
    npus = npus.drop(columns="GEOID")
    print(f"Loaded {len(npus)} NPU polygons")
    return npus


def npu_overlap_labels(nsas: gpd.GeoDataFrame, npus: gpd.GeoDataFrame) -> pd.Series:
    """For each NSA, the NPUs it overlaps with their area share.

    Returns a Series indexed by nsa_geoid with strings like 'J (78%), I (22%)',
    ordered by share of the NSA's area inside each NPU.
    """
    intersections = gpd.overlay(nsas, npus, how="intersection", keep_geom_type=True)
    intersections["share"] = (
        intersections.area
        / nsas.set_index("GEOID").loc[intersections["GEOID"]].area.to_numpy()
    )

    labels = []
    for geoid, group in intersections.groupby("GEOID"):
        ordered = group.sort_values("share", ascending=False)
        labels.append(
            (
                geoid,
                ", ".join(
                    f"{row.npu} ({row.share:.0%})" for row in ordered.itertuples()
                ),
            )
        )

    return pd.Series(dict(labels), name="npus")


def load_income() -> pd.DataFrame:
    """2024 ACS income levels per NSA, joined on GEOID."""
    income = gpd.read_file(INCOME_QUERY_URL)
    income = income[["GEOID", *INCOME_COLUMNS]].rename(columns=INCOME_COLUMNS)
    print(f"Loaded income levels for {len(income)} NSAs")
    return income


# -----------------------------
# Pharmacies (OpenStreetMap)
# -----------------------------


def fetch_overpass() -> dict:
    last_error = None

    for url in OVERPASS_URLS:
        for attempt in (1, 2):
            try:
                print(f"Fetching pharmacies from {url} (attempt {attempt})...")
                response = requests.post(
                    url,
                    data={"data": OVERPASS_QUERY},
                    headers={"User-Agent": USER_AGENT},
                    timeout=180,
                )

                if response.status_code == 200:
                    return response.json()

                print(f"  HTTP {response.status_code}: {response.text[:150]}")

                # 429/406/5xx = throttling or server trouble per the
                # published usage policy: pause 30s, retry once.
                if response.status_code in (429, 406) or response.status_code >= 500:
                    time.sleep(30)
                    continue

                response.raise_for_status()

            except requests.RequestException as ex:
                last_error = ex
                print(f"  request failed: {ex}")
                time.sleep(30)

        print(f"  giving up on {url}")

    raise RuntimeError(f"All Overpass instances failed: {last_error}")


def load_pharmacies() -> gpd.GeoDataFrame:
    cache_path = CACHE_DIR / "pharmacies_overpass.json"

    if cache_path.exists():
        print(f"Using cached Overpass response: {cache_path}")
        data = json.loads(cache_path.read_text())
    else:
        data = fetch_overpass()
        CACHE_DIR.mkdir(parents=True, exist_ok=True)
        cache_path.write_text(json.dumps(data))

    rows = []

    for element in data.get("elements", []):
        tags = element.get("tags", {})
        if "center" in element:
            lon, lat = element["center"]["lon"], element["center"]["lat"]
        else:
            lon, lat = element["lon"], element["lat"]

        kinds = []
        for key in ("amenity", "healthcare", "shop"):
            if tags.get(key) == "pharmacy" or (
                key == "shop" and tags.get(key) == "chemist"
            ):
                kinds.append(tags[key])

        rows.append(
            {
                "osm_type": element["type"],
                "osm_id": element["id"],
                "name": tags.get("name"),
                "dispensing": tags.get("dispensing"),
                "kinds": ";".join(dict.fromkeys(kinds)),
                "longitude": lon,
                "latitude": lat,
            }
        )

    pharmacies = gpd.GeoDataFrame(
        rows,
        geometry=gpd.points_from_xy(
            [r.pop("longitude") for r in rows], [r.pop("latitude") for r in rows]
        ),
        crs="EPSG:4326",
    ).drop_duplicates(subset=["osm_type", "osm_id"])

    print(f"Loaded {len(pharmacies)} pharmacy features from OpenStreetMap")
    return pharmacies


# -----------------------------
# Counts and straight-line distance
# -----------------------------


def count_pharmacies(nsas: gpd.GeoDataFrame, pharmacies: gpd.GeoDataFrame) -> pd.Series:
    joined = gpd.sjoin(
        pharmacies[["geometry"]],
        nsas[["GEOID", "geometry"]].to_crs(pharmacies.crs),
        predicate="within",
        how="inner",
    )
    counts = joined.groupby("GEOID").size()
    return counts.reindex(nsas["GEOID"], fill_value=0)


def nearest_pharmacy(point, pharmacies: gpd.GeoDataFrame):
    """(distance_m, name, osm id, geometry) of the closest pharmacy."""
    distances = pharmacies.geometry.distance(point)
    i = int(np.argmin(distances.to_numpy()))
    row = pharmacies.iloc[i]
    return (
        float(distances.iloc[i]),
        row["name"],
        f"{row['osm_type']}/{row['osm_id']}",
        row.geometry,
    )


# -----------------------------
# GTFS -> bus/rail graphs with along-route distances
# -----------------------------


def ensure_gtfs() -> None:
    needed = ["stops.txt", "routes.txt", "trips.txt", "stop_times.txt", "shapes.txt"]
    if all((GTFS_DIR / f).exists() for f in needed):
        return

    zip_path = CACHE_DIR / "google_transit.zip"
    if not zip_path.exists():
        CACHE_DIR.mkdir(parents=True, exist_ok=True)
        print(f"Downloading MARTA GTFS from {GTFS_ZIP_URL} ...")
        response = requests.get(
            GTFS_ZIP_URL, headers={"User-Agent": USER_AGENT}, timeout=300
        )
        response.raise_for_status()
        zip_path.write_bytes(response.content)

    GTFS_DIR.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(zip_path) as zf:
        zf.extractall(GTFS_DIR)
    print(f"Extracted GTFS to {GTFS_DIR}")


def load_gtfs() -> dict[str, pd.DataFrame]:
    gtfs_dir = GTFS_DIR
    stops = pd.read_csv(gtfs_dir / "stops.txt", dtype=str)
    shapes = pd.read_csv(
        gtfs_dir / "shapes.txt",
        dtype={"shape_id": str, "shape_pt_sequence": "int64"},
        usecols=["shape_id", "shape_pt_sequence", "shape_pt_lat", "shape_pt_lon"],
    )
    trips = pd.read_csv(gtfs_dir / "trips.txt", dtype=str)
    stop_times = pd.read_csv(
        gtfs_dir / "stop_times.txt",
        dtype={"trip_id": str, "stop_id": str, "stop_sequence": "int64"},
        usecols=["trip_id", "stop_id", "stop_sequence"],
    )
    routes = pd.read_csv(gtfs_dir / "routes.txt", dtype=str)

    stop_points = gpd.GeoDataFrame(
        stops[["stop_id", "stop_name"]],
        geometry=gpd.points_from_xy(
            stops.stop_lon.astype(float), stops.stop_lat.astype(float)
        ),
        crs="EPSG:4326",
    ).to_crs(CRS)

    return {
        "stops_points": stop_points,
        "stop_xy": dict(zip(stop_points.stop_id, stop_points.geometry)),
        "shapes": shapes,
        "trips": trips,
        "stop_times": stop_times,
        "routes": routes,
    }


def shape_lines_in_crs(shapes: pd.DataFrame, shape_ids: set) -> dict:
    """Reproject each shape's points to the metric CRS and build LineStrings."""
    selected = shapes[shapes.shape_id.isin(shape_ids)].sort_values(
        ["shape_id", "shape_pt_sequence"]
    )
    points = gpd.GeoDataFrame(
        {"shape_id": selected.shape_id.values},
        geometry=gpd.points_from_xy(
            selected.shape_pt_lon.astype(float), selected.shape_pt_lat.astype(float)
        ),
        crs="EPSG:4326",
    ).to_crs(CRS)

    return {
        shape_id: LineString(group.geometry.values)
        for shape_id, group in points.groupby("shape_id", sort=False)
    }


def build_mode_graph(gtfs: dict, route_types: set) -> tuple[nx.Graph, gpd.GeoDataFrame]:
    """Build an undirected network for one mode.

    Ride edges connect consecutive stops on a trip; weight is the true
    along-route distance from the trip's shape alignment (stops projected
    onto the polyline, differences between consecutive projections).
    Transfer edges connect distinct stops within walking distance.
    """
    route_ids = set(
        gtfs["routes"].loc[gtfs["routes"].route_type.isin(route_types), "route_id"]
    )
    trips = gtfs["trips"][gtfs["trips"].route_id.isin(route_ids)][
        ["trip_id", "shape_id"]
    ]
    stop_times = gtfs["stop_times"][
        gtfs["stop_times"].trip_id.isin(set(trips.trip_id))
    ].merge(trips, on="trip_id")

    print(
        f"Building graph: routes={len(route_ids)} trips={len(trips)} "
        f"shapes={stop_times.shape_id.nunique()}"
    )

    lines = shape_lines_in_crs(gtfs["shapes"], set(stop_times.shape_id.unique()))

    # Project each unique (shape, stop) pair once: distance along the
    # shape polyline where that stop sits.
    pairs = stop_times[["shape_id", "stop_id"]].drop_duplicates()
    along_m: dict[tuple[str, str], float] = {}
    for shape_id, group in pairs.groupby("shape_id", sort=False):
        projected = shapely.line_locate_point(
            lines[shape_id], [gtfs["stop_xy"][s] for s in group.stop_id]
        )
        for stop_id, distance in zip(group.stop_id, projected):
            along_m[(shape_id, stop_id)] = float(distance)

    stop_times = stop_times.sort_values(["trip_id", "stop_sequence"])
    stop_times["along_m"] = [
        along_m[(s, t)] for s, t in zip(stop_times.shape_id, stop_times.stop_id)
    ]

    edges: dict[tuple[str, str], float] = {}
    for _, trip in stop_times.groupby("trip_id", sort=False):
        values = trip[["stop_id", "along_m"]].to_numpy()
        for (a, da), (b, db) in zip(values[:-1], values[1:]):
            if a == b:
                continue
            weight = db - da  # along-route distance between the two stops
            if not np.isfinite(weight) or weight <= 0:
                weight = gtfs["stop_xy"][a].distance(gtfs["stop_xy"][b])
            key = (a, b) if a < b else (b, a)
            if key not in edges or weight < edges[key]:
                edges[key] = float(weight)

    graph = nx.Graph()
    for (a, b), weight in edges.items():
        graph.add_edge(a, b, weight=weight, kind="ride")

    # Walking transfers between distinct stops of the same mode. Only add
    # one where no ride edge exists: add_edge would otherwise overwrite
    # the ride edge's kind (many stops are within walking distance of the
    # next stop on the same route), and transfers must not silently
    # replace actual rides and consume the transfer budget.
    mode_stop_ids = sorted(set(stop_times.stop_id))
    stops = gtfs["stops_points"][gtfs["stops_points"].stop_id.isin(mode_stop_ids)]
    stop_xy = dict(zip(stops.stop_id, stops.geometry))

    tree = shapely.STRtree(stops.geometry.values)
    i_idx, j_idx = tree.query(
        stops.geometry.values, predicate="dwithin", distance=TRANSFER_RADIUS_M
    )
    transfer_edges = 0
    for a, b in zip(i_idx, j_idx):
        if a >= b:
            continue
        stop_a, stop_b = stops.stop_id.values[a], stops.stop_id.values[b]
        key = (stop_a, stop_b) if stop_a < stop_b else (stop_b, stop_a)
        if key in edges:
            continue
        graph.add_edge(
            stop_a,
            stop_b,
            weight=stop_xy[stop_a].distance(stop_xy[stop_b]),
            kind="transfer",
        )
        transfer_edges += 1

    print(
        f"  ride edges={len(edges)} transfer edges={transfer_edges} "
        f"nodes={graph.number_of_nodes()}"
    )
    return graph, stops


# -----------------------------
# Transit shortest path
# -----------------------------


def walk_candidates(
    tree: shapely.STRtree, ids: list, geoms: np.ndarray, point
) -> list[tuple]:
    """Stops within walking radius of a point (else the single nearest)."""
    hits = np.atleast_1d(tree.query(point, predicate="dwithin", distance=WALK_RADIUS_M))
    if len(hits) == 0:
        hits = np.atleast_1d(tree.query_nearest(point))
    return [(ids[int(i)], point.distance(geoms[int(i)])) for i in hits]


def build_transfer_capped_graph(
    graph: nx.Graph, max_transfers: int = MAX_TRANSFERS
) -> nx.DiGraph:
    """Layered copy of the network where transfer edges move down a layer.

    Layer k holds the network reachable after k transfers: ride edges stay
    within a layer, transfer edges go from layer k to k+1 only. A path to
    layer MAX_TRANSFERS therefore uses at most MAX_TRANSFERS transfers,
    which keeps walking-hop chains from substituting for actual rides.
    """
    layered = nx.DiGraph()

    for k in range(max_transfers + 1):
        for u, v, data in graph.edges(data=True):
            if data["kind"] != "ride":
                continue
            layered.add_edge((u, k), (v, k), weight=data["weight"], kind="ride")
            layered.add_edge((v, k), (u, k), weight=data["weight"], kind="ride")
        if k < max_transfers:
            for u, v, data in graph.edges(data=True):
                if data["kind"] != "transfer":
                    continue
                layered.add_edge(
                    (u, k), (v, k + 1), weight=data["weight"], kind="transfer"
                )
                layered.add_edge(
                    (v, k), (u, k + 1), weight=data["weight"], kind="transfer"
                )

    return layered


def transit_legs(layered: nx.DiGraph, src_candidates, dst_candidates) -> dict | None:
    """Shortest path over the transfer-capped network.

    Returns total/ride/walk (meters) and transfer count, or None when the
    mode cannot connect the endpoints within the transfer budget.
    """
    src, dst = "__query_src__", "__query_dst__"
    layered.add_node(src)
    layered.add_node(dst)
    for stop_id, weight in src_candidates:
        layered.add_edge(src, (stop_id, 0), weight=weight, kind="walk")
    for stop_id, weight in dst_candidates:
        for k in range(MAX_TRANSFERS + 1):
            layered.add_edge((stop_id, k), dst, weight=weight, kind="walk")

    try:
        total, path = nx.single_source_dijkstra(layered, src, dst, weight="weight")
        ride = 0.0
        transfers = 0
        for u, v in zip(path[:-1], path[1:]):
            edge = layered[u][v]
            if edge["kind"] == "ride":
                ride += edge["weight"]
            elif edge["kind"] == "transfer":
                transfers += 1
        return {
            "total_m": total,
            "ride_m": ride,
            "walk_m": total - ride,  # endpoint walks + in-network transfers
            "transfers": transfers,
        }
    except nx.NetworkXNoPath:
        return None
    finally:
        layered.remove_node(src)
        layered.remove_node(dst)


# -----------------------------
# Main
# -----------------------------


def main() -> None:
    nsas = load_nsas().to_crs(CRS)
    pharmacies = load_pharmacies().to_crs(CRS)

    pharmacies.drop(columns=["longitude", "latitude"], errors="ignore").to_file(
        DATA_DIR / "pharmacies.geojson", driver="GeoJSON"
    )

    counts = count_pharmacies(nsas, pharmacies)
    zero_geoids = counts[counts == 0].index.tolist()
    print(
        f"Pharmacy counts: {int(counts.sum())} pharmacies in NSAs; "
        f"{len(nsas) - len(zero_geoids)} NSAs have >=1, {len(zero_geoids)} have none"
    )

    ensure_gtfs()
    gtfs = load_gtfs()

    print("Building bus graph...")
    bus_graph, bus_stops = build_mode_graph(gtfs, BUS_ROUTE_TYPES)
    print("Building rail graph...")
    rail_graph, rail_stops = build_mode_graph(gtfs, RAIL_ROUTE_TYPES)

    print(f"Adding transfer cap (max {MAX_TRANSFERS})...")
    bus_layered = build_transfer_capped_graph(bus_graph)
    rail_layered = build_transfer_capped_graph(rail_graph)

    bus_tree = shapely.STRtree(bus_stops.geometry.to_numpy())
    bus_ids = bus_stops.stop_id.tolist()
    bus_geoms = bus_stops.geometry.to_numpy()
    rail_tree = shapely.STRtree(rail_stops.geometry.to_numpy())
    rail_ids = rail_stops.stop_id.tolist()
    rail_geoms = rail_stops.geometry.to_numpy()

    rows = []

    for nsa in nsas.itertuples():
        row = {
            "nsa_geoid": nsa.GEOID,
            "nsa_name": nsa.Name,
            "tot_pop_2024": nsa.tot_pop_2024,
            "pharmacy_count": int(counts[nsa.GEOID]),
        }

        if row["pharmacy_count"] == 0:
            origin = nsa.geometry.representative_point()
            distance_m, ph_name, ph_osm, ph_geom = nearest_pharmacy(origin, pharmacies)

            row.update(
                {
                    "nearest_pharmacy_name": ph_name,
                    "nearest_pharmacy_osm": ph_osm,
                    "straight_line_mi": distance_m / METERS_PER_MILE,
                }
            )

            print(
                f"{nsa.GEOID} ({nsa.Name}): nearest pharmacy {ph_name!r} "
                f"{distance_m:.0f} m away; routing..."
            )

            for mode, layered, tree, ids, geoms in (
                ("bus", bus_layered, bus_tree, bus_ids, bus_geoms),
                ("rail", rail_layered, rail_tree, rail_ids, rail_geoms),
            ):
                src = walk_candidates(tree, ids, geoms, origin)
                dst = walk_candidates(tree, ids, geoms, ph_geom)
                legs = transit_legs(layered, src, dst)
                if legs is None:
                    row[f"{mode}_total_mi"] = None
                    row[f"{mode}_ride_mi"] = None
                    row[f"{mode}_walk_mi"] = None
                    row[f"{mode}_transfers"] = None
                else:
                    row[f"{mode}_total_mi"] = legs["total_m"] / METERS_PER_MILE
                    row[f"{mode}_ride_mi"] = legs["ride_m"] / METERS_PER_MILE
                    row[f"{mode}_walk_mi"] = legs["walk_m"] / METERS_PER_MILE
                    row[f"{mode}_transfers"] = legs["transfers"]

        rows.append(row)

    output = pd.DataFrame(rows)

    race = nsas[["GEOID", *RACE_COLUMNS.values()]].rename(
        columns={"GEOID": "nsa_geoid"}
    )
    output = output.merge(race, how="left", on="nsa_geoid")

    income = load_income()
    output = output.merge(income, how="left", left_on="nsa_geoid", right_on="GEOID")
    if output["total_households_2024"].isna().any():
        missing = output.loc[
            output["total_households_2024"].isna(), "nsa_geoid"
        ].tolist()
        raise RuntimeError(f"Income data missing for NSAs: {missing}")
    output = output.drop(columns="GEOID")

    npus = load_npus().to_crs(CRS)
    output = output.merge(
        npu_overlap_labels(nsas, npus),
        how="left",
        left_on="nsa_geoid",
        right_index=True,
    )
    if output["npus"].isna().any():
        missing = output.loc[output["npus"].isna(), "nsa_geoid"].tolist()
        raise RuntimeError(f"No NPU overlap found for NSAs: {missing}")

    # Every category set should sum to ~100 (small rounding drift is fine);
    # null shares only occur for zero-population NSAs.
    race_sums = output[list(RACE_COLUMNS.values())].sum(axis=1)
    populated = output[output["tot_pop_2024"] > 0]
    drift = race_sums[populated.index].sub(100).abs()
    if drift.max() > 5:
        raise RuntimeError(
            f"Race shares do not sum to 100: worst NSA {drift.idxmax()} "
            f"sums to {race_sums[drift.idxmax()]:.1f}"
        )
    print(
        f"Race shares sum check: max drift {drift.max():.1f} points "
        f"across {len(populated)} populated NSAs"
    )

    output.to_csv(DATA_DIR / "nsa_pharmacy_access.csv", index=False)
    print(f"\nWrote {DATA_DIR / 'nsa_pharmacy_access.csv'} ({len(output)} rows)")

    zero_rows = output[output.pharmacy_count == 0]

    def population_weighted_share(group: pd.DataFrame, column: str) -> float:
        population = group["tot_pop_2024"].fillna(0)
        denominator = population.sum()
        if denominator == 0:
            return float("nan")
        return (group[column].fillna(0) * population).sum() / denominator

    print(
        "\nRace comparison (population-weighted shares, 2024):"
        f"\n  NSAs with a pharmacy:    "
        f"{population_weighted_share(output[output.pharmacy_count > 0], 'pct_nh_white_2024'):.1f}% White, "
        f"{population_weighted_share(output[output.pharmacy_count > 0], 'pct_nh_black_2024'):.1f}% Black, "
        f"{population_weighted_share(output[output.pharmacy_count > 0], 'pct_hispanic_2024'):.1f}% Hispanic, "
        f"{population_weighted_share(output[output.pharmacy_count > 0], 'pct_nh_asian_2024'):.1f}% Asian"
        f"\n  NSAs without a pharmacy: "
        f"{population_weighted_share(zero_rows, 'pct_nh_white_2024'):.1f}% White, "
        f"{population_weighted_share(zero_rows, 'pct_nh_black_2024'):.1f}% Black, "
        f"{population_weighted_share(zero_rows, 'pct_hispanic_2024'):.1f}% Hispanic, "
        f"{population_weighted_share(zero_rows, 'pct_nh_asian_2024'):.1f}% Asian"
    )

    print(
        "\nIncome comparison (2024 median household income):"
        f"\n  NSAs with a pharmacy:    "
        f"${output.loc[output.pharmacy_count > 0, 'med_hh_income_2024'].mean():,.0f} mean, "
        f"${output.loc[output.pharmacy_count > 0, 'med_hh_income_2024'].median():,.0f} median"
        f"\n  NSAs without a pharmacy: "
        f"${zero_rows['med_hh_income_2024'].mean():,.0f} mean, "
        f"${zero_rows['med_hh_income_2024'].median():,.0f} median"
    )

    if len(zero_rows):
        for mode in ("bus", "rail"):
            nulls = zero_rows[f"{mode}_total_mi"].isna().sum()
            print(
                f"{mode}: {len(zero_rows) - nulls} of {len(zero_rows)} "
                f"pharmacy-free NSAs reachable within {MAX_TRANSFERS} transfers"
            )
        print("\nNSAs without any pharmacy:")
        print(
            zero_rows[
                [
                    "nsa_geoid",
                    "nsa_name",
                    "straight_line_mi",
                    "bus_total_mi",
                    "bus_transfers",
                    "rail_total_mi",
                    "rail_transfers",
                ]
            ].to_string(index=False)
        )


if __name__ == "__main__":
    main()
