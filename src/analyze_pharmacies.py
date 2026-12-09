# /// script
# requires-python = ">=3.13"
# dependencies = [
#     "geopandas",
#     "networkx",
#     "osmnx",
#     "requests",
#     "scikit-learn",
# ]
# ///
"""Pharmacy access analysis for MARTA NSAs (Neighborhood Statistical Areas).

Produces three tables (written to data/raw/):
  - nsa_pharmacy_access.csv  one row per NSA: counts, 2024 ACS income levels,
                             race/ethnicity shares, the centroid-based model
                             (straight-line nearest pharmacy from the NSA
                             representative point + bus/rail trips to it,
                             with boarding stops of each hop), and the
                             intersection-based augmentation (per-mode
                             best/worst distances to each intersection's own
                             nearest pharmacy, both endpoint pharmacies
                             identified)
  - bus_stop_pharmacy_walk.csv  one row per MARTA bus stop inside an NSA, with
                             its true street-network walking distance to the
                             walking-nearest pharmacy (wherever it is)
  - intersection_pharmacy_access.csv  one row per city intersection (walk
                             network nodes where 3+ street segments meet), with
                             the NSA it falls inside (blank on NSA boundaries)
                             and per-mode nearest pharmacy + distance

Walking distances use the cached OSM walk network (data/cache/, one-time
download via osmnx); transit distances use the transfer-capped GTFS bus/rail
graphs built from shapes.txt. Nearest-pharmacy selection never uses an NSA
representative point: it is resolved per bus stop and per intersection by
shortest walking distance, and per NSA by the best-case intersection.

Caches (data/cache/, gitignored): Overpass response, GTFS feed, walk graph.
"""

import itertools
import json
import math
import time
import zipfile
from pathlib import Path

import geopandas as gpd
import networkx as nx
import numpy as np
import pandas as pd
import requests
import shapely
from shapely.geometry import LineString, Point

# -----------------------------
# Configuration
# -----------------------------

DATA_DIR = Path(__file__).resolve().parent.parent / "data"
RAW_DIR = DATA_DIR / "raw"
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

# shop=chemist is frequently misapplied to non-drugstore businesses (e.g.
# vehicle emissions testing stations); exclude the obvious ones. Only
# applies to chemist-only features, never to amenity/healthcare=pharmacy.
NON_PHARMACY_CHEMIST_PATTERNS = ("emission",)

# Walkable street network (OSM, via osmnx) covering the same metro bbox as
# the pharmacy fetch, so out-of-city pharmacies are reachable on foot.
WALK_BBOX = (-84.68, 33.58, -84.18, 33.92)  # west, south, east, north
WALK_GRAPH_CACHE = CACHE_DIR / "atlanta_walk.graphml"
INTERSECTION_MIN_DEGREE = 3  # nodes where 3+ walkable segments meet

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


# -----------------------------
# Walkable street network (OSM via osmnx)
# -----------------------------


def ensure_walk_network() -> "nx.Graph":
    """Cached undirected walkable street graph for the metro bbox."""
    import osmnx as ox

    if WALK_GRAPH_CACHE.exists():
        print(f"Using cached walk network: {WALK_GRAPH_CACHE}")
        return ox.load_graphml(WALK_GRAPH_CACHE)

    print(f"Downloading walk network for bbox {WALK_BBOX} (one-time)...")
    # Identify the app per Overpass usage policy; prefer the NA instance
    # over the overloaded main server.
    if hasattr(ox.settings, "overpass_url"):
        ox.settings.overpass_url = "https://ovp.dresel.systems/api-na/interpreter"
    ox.settings.overpass_timeout = 900

    G = ox.graph_from_bbox(
        bbox=WALK_BBOX, network_type="walk", simplify=True, retain_all=True
    )
    G = ox.convert.to_undirected(G)
    print(f"Walk network: {G.number_of_nodes()} nodes, {G.number_of_edges()} edges")

    WALK_GRAPH_CACHE.parent.mkdir(parents=True, exist_ok=True)
    ox.save_graphml(G, WALK_GRAPH_CACHE)
    print(f"Saved walk network cache: {WALK_GRAPH_CACHE}")
    return G


def bridge_components(walk_graph) -> "nx.Graph":
    """Connect every disconnected component to the rest of the network.

    Street islands are artifacts of the OSM extract (a connecting way is
    missing or excluded by the network filter), not of the real world, so
    each component is joined to the main network by a bridge edge between
    its nearest node pair, weighted by the straight-line distance between
    them. Without this, intersections and stops on such components would
    have no nearest pharmacy at all.
    """
    components = sorted(nx.connected_components(walk_graph), key=len, reverse=True)
    print(f"Walk network components: {len(components)}")
    if len(components) <= 1:
        return walk_graph

    main_nodes = list(components[0])
    main_lats = [walk_graph.nodes[n]["y"] for n in main_nodes]
    main_lons = [walk_graph.nodes[n]["x"] for n in main_nodes]
    tree = shapely.STRtree(gpd.points_from_xy(main_lons, main_lats))

    bridges = 0
    max_bridge_m = 0.0
    for component in components[1:]:
        best = None
        for node in component:
            point = Point(walk_graph.nodes[node]["x"], walk_graph.nodes[node]["y"])
            i = int(np.atleast_1d(tree.query_nearest(point))[0])
            other = main_nodes[i]
            lat1, lon1 = walk_graph.nodes[node]["y"], walk_graph.nodes[node]["x"]
            lat2, lon2 = main_lats[i], main_lons[i]
            d_m = (
                6371000
                * 2
                * math.asin(
                    math.sqrt(
                        math.sin(math.radians(lat2 - lat1) / 2) ** 2
                        + math.cos(math.radians(lat1))
                        * math.cos(math.radians(lat2))
                        * math.sin(math.radians(lon2 - lon1) / 2) ** 2
                    )
                )
            )
            if best is None or d_m < best[0]:
                best = (d_m, node, other)
        if best is None:
            continue
        d_m, node, other = best
        walk_graph.add_edge(node, other, length=d_m, kind="bridge")
        bridges += 1
        max_bridge_m = max(max_bridge_m, d_m)

    print(
        f"Bridged {bridges} street islands to the main network "
        f"(longest bridge {max_bridge_m:.0f} m)"
    )
    return walk_graph


def multi_source_nearest_labeled(graph, seeds, weight_of) -> tuple[dict, dict]:
    """Dijkstra from several seed nodes, remembering which seed won.

    seeds: {node: (initial_cost, label)}; weight_of(u, v, edge_attrs) -> cost.
    Returns (dist, label): per-node shortest cost and the winning label.
    """
    import heapq

    dist: dict = {}
    label: dict = {}
    heap = []
    counter = 0
    for node, (cost, lab) in seeds.items():
        if cost < dist.get(node, float("inf")):
            dist[node] = cost
            label[node] = lab
            heapq.heappush(heap, (cost, counter, node))
            counter += 1

    adjacency = graph.adj if hasattr(graph, "adj") else graph
    while heap:
        d, _, node = heapq.heappop(heap)
        if d > dist.get(node, float("inf")):
            continue
        lab = label[node]
        for nbr, edges in adjacency[node].items():
            weight = weight_of(edges)
            nd = d + weight
            if nd < dist.get(nbr, float("inf")):
                dist[nbr] = nd
                label[nbr] = lab
                heapq.heappush(heap, (nd, counter, nbr))
                counter += 1

    return dist, label


def walk_edge_weight(edge_attrs) -> float:
    """Weight of a street edge for a MultiGraph adjacency entry."""
    if isinstance(edge_attrs, dict) and "length" in edge_attrs:
        return edge_attrs["length"]
    return min(attrs.get("length", float("inf")) for attrs in edge_attrs.values())


def transit_edge_weight(edge_attrs) -> float:
    """Weight of a layered transit-graph edge (DiGraph adjacency entry)."""
    return edge_attrs["weight"]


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

        # chemist-only features whose name describes a non-drugstore
        # business (e.g. vehicle emissions testing) are mapping errors
        if (
            tags.get("amenity") != "pharmacy"
            and tags.get("healthcare") != "pharmacy"
            and any(
                pattern in (tags.get("name") or "").lower()
                for pattern in NON_PHARMACY_CHEMIST_PATTERNS
            )
        ):
            continue

        # display name: OSM name, else street address -- a blank name cell
        # would read as missing data
        name = tags.get("name")
        if not name and tags.get("addr:street"):
            name = " ".join(
                part
                for part in (
                    tags.get("addr:housenumber"),
                    tags.get("addr:street"),
                )
                if part
            )

        rows.append(
            {
                "osm_type": element["type"],
                "osm_id": element["id"],
                "name": name,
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

    # Collapse co-located representations of the same physical store: OSM
    # often maps a pharmacy as a node AND as its building footprint, which
    # would double-count stores inside NSAs. Same-name features within 150 m
    # are one store; keep the node (or lowest id) for determinism.
    metric = pharmacies.to_crs("EPSG:26967")  # so distances are in meters
    order = sorted(
        range(len(pharmacies)),
        key=lambda i: (
            {"node": 0, "relation": 1, "way": 2}.get(pharmacies.iloc[i]["osm_type"], 3),
            pharmacies.iloc[i]["osm_id"],
        ),
    )
    keep: list[int] = []
    dropped: set[int] = set()
    for i in order:
        if i in dropped:
            continue
        keep.append(i)
        representative = metric.iloc[i]
        for j in order:
            if j == i or j in dropped:
                continue
            other = metric.iloc[j]
            if (
                other["name"]
                and other["name"] == representative["name"]
                and other.geometry.distance(representative.geometry) <= 150
            ):
                dropped.add(j)

    pharmacies = pharmacies.iloc[sorted(keep)].reset_index(drop=True)
    print(
        f"Loaded {len(pharmacies)} pharmacies after cleaning "
        f"({len(dropped)} co-located duplicates removed)"
    )
    return pharmacies


# -----------------------------
# Counts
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


def pharmacy_identity(pharmacies: gpd.GeoDataFrame, index: int) -> tuple:
    """(name, 'type/id') for the pharmacy at position index."""
    row = pharmacies.iloc[index]
    return row["name"], f"{row['osm_type']}/{row['osm_id']}"


def nearest_pharmacy(point, pharmacies: gpd.GeoDataFrame):
    """(distance_m, name, osm id, geometry) of the straight-line-nearest
    pharmacy to a point (the centroid-based model's selection rule)."""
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
        for (a, da), (b, db) in itertools.pairwise(values):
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


def extract_hops(path, layered) -> list:
    """Ordered stop sequences for each ride leg in a layered path.

    A hop is one maximal ride leg; its list holds every stop traversed on
    that leg, boarding stop first, alighting stop last. Layered node ids are
    (stop_id, layer) tuples; the query super-nodes are plain strings and only
    ever appear on walk edges, never inside a ride leg.
    """
    hops = []
    current = None
    for u, v in itertools.pairwise(path):
        kind = layered[u][v]["kind"]
        if kind != "ride":
            if current:
                hops.append(current)
                current = None
            continue
        if current is None:
            current = [u[0] if isinstance(u, tuple) else u]
        current.append(v[0] if isinstance(v, tuple) else v)
    if current:
        hops.append(current)
    return hops


def transit_legs(layered: nx.DiGraph, src_candidates, dst_candidates) -> dict | None:
    """Shortest path over the transfer-capped network.

    Returns total/ride/walk (meters), the stop sequences of each ride leg
    (hops), and the number of transfers -- a transfer is a change between
    two ride legs, no matter how much walking it involves; walking before
    the first or after the last ride is just walking. Returns None when the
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
        for u, v in itertools.pairwise(path):
            edge = layered[u][v]
            if edge["kind"] == "ride":
                ride += edge["weight"]
        hops = extract_hops(path, layered)
        transfers = max(0, len(hops) - 1)
        return {
            "total_m": total,
            "ride_m": ride,
            "walk_m": total - ride,  # endpoint walks + in-network transfers
            "transfers": transfers,
            "hops": hops,
        }
    except nx.NetworkXNoPath:
        return None
    finally:
        layered.remove_node(src)
        layered.remove_node(dst)


# -----------------------------
# Per-mode nearest pharmacy labels (transit)
# -----------------------------


def mode_stop_labels(layered, tree, ids, geoms, pharmacies) -> dict:
    """Best trip (ride + destination walk) from each stop of a mode.

    One labeled backward multi-source Dijkstra over the transfer-capped
    graph, seeded from every pharmacy's destination stop set at every layer.
    Returns {stop_id: (total_m, pharmacy_index)}.
    """
    seeds = {}
    for p_idx in range(len(pharmacies)):
        ph_geom = pharmacies.geometry.iloc[p_idx]
        for stop_id, walk_m in walk_candidates(tree, ids, geoms, ph_geom):
            for k in range(MAX_TRANSFERS + 1):
                node = (stop_id, k)
                if walk_m < seeds.get(node, (float("inf"), None))[0]:
                    seeds[node] = (walk_m, p_idx)

    reversed_graph = layered.reverse(copy=True)
    dist, label = multi_source_nearest_labeled(
        reversed_graph, seeds, transit_edge_weight
    )
    labels = {}
    for node, d in dist.items():
        if isinstance(node, tuple) and node[1] == 0:
            labels[node[0]] = (d, label[node])
    return labels


# -----------------------------
# Tables
# -----------------------------


def build_stops_table(
    bus_stops, nsas, walk_graph, walk_dist, walk_label, pharmacies
) -> pd.DataFrame:
    """One row per MARTA bus stop in the city: walking distance to the
    walking-nearest pharmacy (wherever it is)."""
    import osmnx as ox

    joined = gpd.sjoin(
        bus_stops[["stop_id", "stop_name", "geometry"]],
        nsas[["GEOID", "Name", "geometry"]],
        how="left",
        predicate="within",
    )
    # prefer an NSA assignment over a boundary-blank on duplicates
    joined = joined.sort_values("Name", na_position="last").drop_duplicates(
        subset="stop_id", keep="first"
    )

    dissolved = nsas.geometry.union_all().buffer(0.1)
    joined_wgs = joined.to_crs("EPSG:4326")
    nodes = ox.distance.nearest_nodes(
        walk_graph,
        X=joined_wgs.geometry.x.to_numpy(),
        Y=joined_wgs.geometry.y.to_numpy(),
    )

    rows = []
    skipped_outside = 0
    unlabeled = 0
    for (_, stop_row), node in zip(joined.iterrows(), nodes):
        if not dissolved.covers(stop_row.geometry):
            skipped_outside += 1
            continue
        if node not in walk_dist:
            unlabeled += 1
            continue
        ph_name, ph_osm = pharmacy_identity(pharmacies, walk_label[node])
        rows.append(
            {
                "stop_id": stop_row["stop_id"],
                "stop_name": stop_row["stop_name"],
                "nsa_name": stop_row["Name"] if pd.notna(stop_row["Name"]) else None,
                "nearest_pharmacy_name": ph_name,
                "nearest_pharmacy_osm": ph_osm,
                "walk_mi": walk_dist[node] / METERS_PER_MILE,
            }
        )

    if skipped_outside:
        print(f"  dropped {skipped_outside} stops outside the NSA footprint")
    if unlabeled:
        print(
            f"  WARNING: {unlabeled} stops are on street components with no "
            f"reachable pharmacy; left out"
        )
    table = pd.DataFrame(rows)
    print(f"Bus stop table: {len(table)} stops")
    return table


def build_intersections_table(
    walk_graph, node_ids, nsas, walk_dist, walk_label, pharmacies, transit_label_sets
) -> pd.DataFrame:
    """One row per city intersection (walk-network node meeting 3+ street
    segments, counted on the raw network before bridging), with per-mode
    nearest pharmacy and distance."""
    print(f"Intersections (nodes meeting 3+ segments): {len(node_ids)}")

    xs = [walk_graph.nodes[n]["x"] for n in node_ids]
    ys = [walk_graph.nodes[n]["y"] for n in node_ids]
    points = gpd.GeoDataFrame(
        {"osmid": node_ids, "longitude": xs, "latitude": ys},
        geometry=gpd.points_from_xy(xs, ys),
        crs="EPSG:4326",
    ).to_crs(CRS)

    joined = gpd.sjoin(
        points,
        nsas[["GEOID", "Name", "geometry"]],
        how="left",
        predicate="within",
    )
    joined = joined.sort_values("Name", na_position="last").drop_duplicates(
        subset="osmid", keep="first"
    )
    dissolved = nsas.geometry.union_all().buffer(0.1)
    outside = joined["Name"].isna() & ~joined.geometry.map(
        lambda g: dissolved.covers(g)
    )
    n_outside = int(outside.sum())
    joined = joined[~outside]
    n_blank = int(joined["Name"].isna().sum())
    n_inside = int(joined["Name"].notna().sum())
    print(
        f"  {n_inside} inside exactly one NSA, {n_blank} on NSA boundaries "
        f"(blank), {n_outside} outside the city (dropped)"
    )

    rows = []
    for point_row in joined.itertuples():
        row = {
            "osmid": point_row.osmid,
            "longitude": point_row.longitude,
            "latitude": point_row.latitude,
            "nsa_name": point_row.Name if pd.notna(point_row.Name) else None,
        }

        if point_row.osmid in walk_dist:
            p_idx = walk_label[point_row.osmid]
            ph_name, ph_osm = pharmacy_identity(pharmacies, p_idx)
            row["walk_mi"] = walk_dist[point_row.osmid] / METERS_PER_MILE
            row["walk_nearest_pharmacy_name"] = ph_name
            row["walk_nearest_pharmacy_osm"] = ph_osm
        else:
            row["walk_mi"] = None
            row["walk_nearest_pharmacy_name"] = None
            row["walk_nearest_pharmacy_osm"] = None

        for mode, _layered, tree, ids, geoms, labels in transit_label_sets:
            best = None
            for stop_id, walk_m in walk_candidates(
                tree, ids, geoms, point_row.geometry
            ):
                entry = labels.get(stop_id)
                if entry is None:
                    continue
                total = walk_m + entry[0]
                if best is None or total < best[0]:
                    best = (total, entry[1])
            if best is None:
                row[f"{mode}_mi"] = None
                row[f"{mode}_nearest_pharmacy_name"] = None
                row[f"{mode}_nearest_pharmacy_osm"] = None
            else:
                total_m, p_idx = best
                ph_name, ph_osm = pharmacy_identity(pharmacies, p_idx)
                row[f"{mode}_mi"] = total_m / METERS_PER_MILE
                row[f"{mode}_nearest_pharmacy_name"] = ph_name
                row[f"{mode}_nearest_pharmacy_osm"] = ph_osm

        rows.append(row)

    return pd.DataFrame(rows)


def aggregate_nsas_from_intersections(intersections: pd.DataFrame) -> pd.DataFrame:
    """Per-NSA per-mode best/worst distance to each intersection's own
    mode-nearest pharmacy, with the pharmacy of each endpoint identified.

    best = the shortest distance from any intersection in the NSA to that
    intersection's nearest pharmacy (by mode); worst = the longest. The two
    endpoints generally identify different pharmacies.
    """
    assigned = intersections[intersections["nsa_name"].notna()]
    records = {}

    for nsa_name, group in assigned.groupby("nsa_name"):
        rec = {"nsa_name": nsa_name}
        for mode in ("walk", "bus", "rail"):
            col = f"{mode}_mi"
            sub = group[group[col].notna()]
            if sub.empty:
                for key in (
                    "best_mi",
                    "worst_mi",
                    "avg_mi",
                    "best_pharmacy_name",
                    "best_pharmacy_osm",
                    "worst_pharmacy_name",
                    "worst_pharmacy_osm",
                ):
                    rec[f"{mode}_{key}"] = None
                continue
            best_row = sub.loc[sub[col].idxmin()]
            worst_row = sub.loc[sub[col].idxmax()]
            rec[f"{mode}_best_mi"] = float(best_row[col])
            rec[f"{mode}_worst_mi"] = float(worst_row[col])
            rec[f"{mode}_avg_mi"] = float(sub[col].mean())
            rec[f"{mode}_best_pharmacy_name"] = best_row[
                f"{mode}_nearest_pharmacy_name"
            ]
            rec[f"{mode}_best_pharmacy_osm"] = best_row[f"{mode}_nearest_pharmacy_osm"]
            rec[f"{mode}_worst_pharmacy_name"] = worst_row[
                f"{mode}_nearest_pharmacy_name"
            ]
            rec[f"{mode}_worst_pharmacy_osm"] = worst_row[
                f"{mode}_nearest_pharmacy_osm"
            ]
        records[nsa_name] = rec

    return pd.DataFrame.from_dict(records, orient="index")


# -----------------------------
# Main
# -----------------------------


def main() -> None:
    nsas = load_nsas().to_crs(CRS)
    pharmacies = load_pharmacies().to_crs(CRS)

    # GeoJSON requires WGS 84 lon/lat (RFC 7946); write the standard CRS
    pharmacies.drop(columns=["longitude", "latitude"], errors="ignore").to_crs(
        "EPSG:4326"
    ).to_file(RAW_DIR / "pharmacies.geojson", driver="GeoJSON")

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

    print("Loading walkable street network...")
    walk_graph = ensure_walk_network()

    # city intersections are defined on the raw street network: bridge edges
    # (added next) must not turn street bends into intersections
    intersection_node_ids = [
        n for n in walk_graph.nodes if len(walk_graph.adj[n]) >= INTERSECTION_MIN_DEGREE
    ]
    walk_graph = bridge_components(walk_graph)

    # Snap pharmacies to the walk network; label every node with the
    # walking-nearest pharmacy in one multi-source pass.
    import osmnx as ox

    # snapping must use lon/lat, not the projected analysis CRS
    pharmacies_wgs = pharmacies.to_crs("EPSG:4326")
    ph_nodes, ph_snap = ox.distance.nearest_nodes(
        walk_graph,
        X=pharmacies_wgs.geometry.x.to_numpy(),
        Y=pharmacies_wgs.geometry.y.to_numpy(),
        return_dist=True,
    )
    print(f"Pharmacy snap distances: max {float(np.max(ph_snap)):.0f} m")
    seeds = {node: (0.0, p_idx) for p_idx, node in enumerate(ph_nodes)}
    walk_dist, walk_label = multi_source_nearest_labeled(
        walk_graph, seeds, walk_edge_weight
    )
    print(f"Walk labels resolved for {len(walk_dist)} network nodes")

    transit_label_sets = (
        (
            "bus",
            bus_layered,
            bus_tree,
            bus_ids,
            bus_geoms,
            mode_stop_labels(bus_layered, bus_tree, bus_ids, bus_geoms, pharmacies),
        ),
        (
            "rail",
            rail_layered,
            rail_tree,
            rail_ids,
            rail_geoms,
            mode_stop_labels(rail_layered, rail_tree, rail_ids, rail_geoms, pharmacies),
        ),
    )

    # ---- bus stop table ----
    print("Building bus stop walking-distance table...")
    stops_table = build_stops_table(
        bus_stops, nsas, walk_graph, walk_dist, walk_label, pharmacies
    )
    stops_table.to_csv(RAW_DIR / "bus_stop_pharmacy_walk.csv", index=False)
    print(f"Wrote {RAW_DIR / 'bus_stop_pharmacy_walk.csv'} ({len(stops_table)} rows)")

    # ---- intersections table ----
    print("Building intersections table...")
    intersections = build_intersections_table(
        walk_graph,
        intersection_node_ids,
        nsas,
        walk_dist,
        walk_label,
        pharmacies,
        transit_label_sets,
    )
    intersections.to_csv(RAW_DIR / "intersection_pharmacy_access.csv", index=False)
    print(
        f"Wrote {RAW_DIR / 'intersection_pharmacy_access.csv'} "
        f"({len(intersections)} rows)"
    )

    # ---- NSA table ----
    nsa_summary = aggregate_nsas_from_intersections(intersections)
    nsas_named = nsas.rename(columns={"Name": "nsa_name"})

    rows = []
    for nsa in nsas_named.itertuples():
        row = {
            "nsa_name": nsa.nsa_name,
            "tot_pop_2024": nsa.tot_pop_2024,
            "pharmacy_count": int(counts[nsa.GEOID]),
        }

        # centroid-based model (retained): straight-line nearest pharmacy
        # from the NSA representative point, with transit trips from stops
        # near that point to that same pharmacy
        origin = nsa.geometry.representative_point()
        distance_m, ph_name, ph_osm, ph_geom = nearest_pharmacy(origin, pharmacies)
        row.update(
            {
                "nearest_pharmacy_name": ph_name,
                "nearest_pharmacy_osm": ph_osm,
                "straight_line_mi": distance_m / METERS_PER_MILE,
            }
        )

        for mode, layered, tree, ids, geoms in (
            ("bus", bus_layered, bus_tree, bus_ids, bus_geoms),
            ("rail", rail_layered, rail_tree, rail_ids, rail_geoms),
        ):
            src_candidates = walk_candidates(tree, ids, geoms, origin)
            dst_candidates = walk_candidates(tree, ids, geoms, ph_geom)
            legs = transit_legs(layered, src_candidates, dst_candidates)
            if legs is None:
                for key in ("total_mi", "ride_mi", "walk_mi", "transfers"):
                    row[f"{mode}_{key}"] = None
                hops = [None] * (MAX_TRANSFERS + 1)
            else:
                row[f"{mode}_total_mi"] = legs["total_m"] / METERS_PER_MILE
                row[f"{mode}_ride_mi"] = legs["ride_m"] / METERS_PER_MILE
                row[f"{mode}_walk_mi"] = legs["walk_m"] / METERS_PER_MILE
                row[f"{mode}_transfers"] = legs["transfers"]
                hops = legs["hops"] + [None] * (MAX_TRANSFERS + 1 - len(legs["hops"]))
            # each hop cell holds THE stop where that ride leg boards -- the
            # first stop of the leg's route; empty when the trip concludes
            # with fewer legs
            for hop_name, leg_stops in zip(("first", "second", "third"), hops):
                row[f"{mode}_{hop_name}_hop_stop"] = leg_stops[0] if leg_stops else None

        # intersection-based augmentation: per-mode best/worst distances,
        # each endpoint being some intersection's own nearest pharmacy
        summary = (
            nsa_summary.loc[nsa.nsa_name] if nsa.nsa_name in nsa_summary.index else None
        )
        if summary is None:
            print(
                f"WARNING: {nsa.GEOID} ({nsa.nsa_name}) has no assigned "
                f"intersections; per-mode best/worst left blank"
            )
        else:
            for mode in ("walk", "bus", "rail"):
                for key in (
                    "best_pharmacy_name",
                    "best_pharmacy_osm",
                    "best_mi",
                    "avg_mi",
                    "worst_pharmacy_name",
                    "worst_pharmacy_osm",
                    "worst_mi",
                ):
                    row[f"{mode}_{key}"] = summary.get(f"{mode}_{key}")

        rows.append(row)

    output = pd.DataFrame(rows)

    # demographic and income attributes join by NSA name; the GEOID never
    # reaches the output table
    nsas_named = nsas.rename(columns={"Name": "nsa_name"})
    income = load_income()
    nsas_named = nsas_named.merge(income, how="left", left_on="GEOID", right_on="GEOID")
    attribute_columns = [
        *RACE_COLUMNS.values(),
        *INCOME_COLUMNS.values(),
    ]
    output = output.merge(
        nsas_named[["nsa_name", *attribute_columns]], how="left", on="nsa_name"
    )
    if output[attribute_columns].isna().all(axis=1).any():
        missing = output.loc[
            output[attribute_columns].isna().all(axis=1), "nsa_name"
        ].tolist()
        raise RuntimeError(f"Demographic/income data missing for NSAs: {missing}")

    # every category set should sum to ~100 (small rounding drift is fine);
    # null shares only occur for zero-population NSAs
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

    output.to_csv(RAW_DIR / "nsa_pharmacy_access.csv", index=False)
    print(f"\nWrote {RAW_DIR / 'nsa_pharmacy_access.csv'} ({len(output)} rows)")

    zero_rows = output[output.pharmacy_count == 0]

    def population_weighted_share(group: pd.DataFrame, column: str) -> float:
        population = group["tot_pop_2024"].fillna(0)
        denominator = population.sum()
        if denominator == 0:
            return float("nan")
        return (group[column].fillna(0) * population).sum() / denominator

    with_ph = output[output.pharmacy_count > 0]
    print(
        "\nRace comparison (population-weighted shares, 2024):"
        f"\n  NSAs with a pharmacy:    "
        f"{population_weighted_share(with_ph, 'pct_nh_white_2024'):.1f}% White, "
        f"{population_weighted_share(with_ph, 'pct_nh_black_2024'):.1f}% Black, "
        f"{population_weighted_share(with_ph, 'pct_hispanic_2024'):.1f}% Hispanic, "
        f"{population_weighted_share(with_ph, 'pct_nh_asian_2024'):.1f}% Asian"
        f"\n  NSAs without a pharmacy: "
        f"{population_weighted_share(zero_rows, 'pct_nh_white_2024'):.1f}% White, "
        f"{population_weighted_share(zero_rows, 'pct_nh_black_2024'):.1f}% Black, "
        f"{population_weighted_share(zero_rows, 'pct_hispanic_2024'):.1f}% Hispanic, "
        f"{population_weighted_share(zero_rows, 'pct_nh_asian_2024'):.1f}% Asian"
    )
    print(
        "\nIncome comparison (2024 median household income):"
        f"\n  NSAs with a pharmacy:    "
        f"${with_ph['med_hh_income_2024'].mean():,.0f} mean, "
        f"${with_ph['med_hh_income_2024'].median():,.0f} median"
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
                    "nsa_name",
                    "straight_line_mi",
                    "walk_best_mi",
                    "walk_avg_mi",
                    "bus_total_mi",
                    "bus_transfers",
                    "rail_total_mi",
                    "rail_transfers",
                ]
            ].to_string(index=False)
        )


if __name__ == "__main__":
    main()
