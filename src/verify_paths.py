# /// script
# requires-python = ">=3.13"
# dependencies = ["geopandas", "networkx", "numpy", "pandas", "requests", "scikit-learn", "shapely"]
# ///
"""Spot-verify a single NSA's centroid-based bus trip from the access table.

Usage: uv run verify_paths.py "NSA I03"
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import analyze_pharmacies as ap  # noqa: E402

import networkx as nx  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
import shapely  # noqa: E402

geoid = (sys.argv[1] if len(sys.argv) > 1 else "NSA I03").replace("_", " ")

results = pd.read_csv(ap.DATA_DIR / "nsa_pharmacy_access.csv")
row = results[results.nsa_name == geoid]
if row.empty:
    raise SystemExit(f"{geoid!r} not found in nsa_pharmacy_access.csv")
row = row.iloc[0]

nsas = ap.load_nsas().to_crs(ap.CRS)
nsa = nsas[nsas.GEOID == geoid.replace(" ", "")].iloc[0]
pharmacies = ap.load_pharmacies().to_crs(ap.CRS)

osm_type, osm_id = row["nearest_pharmacy_osm"].split("/")
ph = pharmacies[
    (pharmacies.osm_type == osm_type) & (pharmacies.osm_id.astype(str) == osm_id)
].iloc[0]

ap.ensure_gtfs()
gtfs = ap.load_gtfs()
bus_graph, bus_stops = ap.build_mode_graph(gtfs, ap.BUS_ROUTE_TYPES)
names = dict(zip(gtfs["stops_points"].stop_id, gtfs["stops_points"].stop_name))
bus_tree = shapely.STRtree(bus_stops.geometry.to_numpy())
bus_ids = bus_stops.stop_id.tolist()
bus_geoms = bus_stops.geometry.to_numpy()

origin = nsa.geometry.representative_point()
src = ap.walk_candidates(bus_tree, bus_ids, bus_geoms, origin)
dst = ap.walk_candidates(bus_tree, bus_ids, bus_geoms, ph.geometry)

print(
    f"=== {geoid} -> {row['nearest_pharmacy_name']!r} "
    f"(straight-line {row['straight_line_mi']:.2f} mi, table total {row['bus_total_mi']} mi)"
)
print(
    f"origin stops near the representative point: "
    f"{[names.get(s, s) for s, _ in src][:8]}"
)
print(f"destination stops near the pharmacy: {[names.get(s, s) for s, _ in dst][:8]}")

layered = ap.build_transfer_capped_graph(bus_graph)
legs = ap.transit_legs(layered, src, dst)
if legs is None:
    print(f"path: NO PATH within {ap.MAX_TRANSFERS} transfers")
    raise SystemExit

print(
    f"total {legs['total_m']:.0f} m | ride {legs['ride_m']:.0f} m | "
    f"walk {legs['walk_m']:.0f} m | transfers {legs['transfers']} | "
    f"hops {[[names.get(s, s) for s in leg] for leg in legs['hops']]}"
)

layered.add_node("__src__")
layered.add_node("__dst__")
for s, w in src:
    layered.add_edge("__src__", (s, 0), weight=w, kind="walk")
for s, w in dst:
    for k in range(ap.MAX_TRANSFERS + 1):
        layered.add_edge((s, k), "__dst__", weight=w, kind="walk")
_, path = nx.single_source_dijkstra(layered, "__src__", "__dst__", weight="weight")


def label(node):
    return names.get(node[0], node[0]) if isinstance(node, tuple) else node


print("path legs:")
for u, v in zip(path[:-1], path[1:]):
    e = layered[u][v]
    kind = {"ride": "RIDE", "transfer": "WALK-XFER", "walk": "WALK"}[e["kind"]]
    print(f"   {kind} {e['weight']:.0f} m: {label(u)!r} -> {label(v)!r}")
