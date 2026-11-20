# /// script
# requires-python = ">=3.13"
# dependencies = ["geopandas", "networkx", "pandas", "requests", "shapely"]
# ///
"""Spot-verify transit paths from analyze_pharmacies.py for 3 NSAs."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import analyze_pharmacies as ap  # noqa: E402

import geopandas as gpd  # noqa: E402
import networkx as nx  # noqa: E402
import pandas as pd  # noqa: E402
import shapely  # noqa: E402

data = ap.DATA_DIR
nsas = ap.load_nsas().to_crs(ap.CRS)
pharmacies = ap.load_pharmacies().to_crs(ap.CRS)
ap.ensure_gtfs()
gtfs = ap.load_gtfs()

bus_graph, bus_stops = ap.build_mode_graph(gtfs, ap.BUS_ROUTE_TYPES)
names = dict(zip(gtfs["stops_points"].stop_id, gtfs["stops_points"].stop_name))
bus_tree = shapely.STRtree(bus_stops.geometry.to_numpy())
bus_ids = bus_stops.stop_id.tolist()
bus_geoms = bus_stops.geometry.to_numpy()

results = pd.read_csv(data / "nsa_pharmacy_access.csv")

for geoid in ("NSAE01",):
    nsa = nsas[nsas.GEOID == geoid].iloc[0]
    origin = nsa.geometry.representative_point()
    dist_m, ph_name, ph_osm, ph_geom = ap.nearest_pharmacy(origin, pharmacies)

    print(f"\n=== {geoid} ({nsa.Name}) -> {ph_name} ({dist_m:.0f} m straight)")
    print("CSV row:")
    print(results[results.nsa_geoid == geoid].T.to_string(header=False))

    src = ap.walk_candidates(bus_tree, bus_ids, bus_geoms, origin)
    dst = ap.walk_candidates(bus_tree, bus_ids, bus_geoms, ph_geom)
    print(
        f"origin stops within {ap.WALK_RADIUS_M:.0f} m: "
        f"{[(names.get(s, s), round(w)) for s, w in src]}"
    )
    print(
        f"dest stops within {ap.WALK_RADIUS_M:.0f} m: "
        f"{[(names.get(s, s), round(w)) for s, w in dst]}"
    )

    # rebuild the exact shortest path on the transfer-capped network
    layered = ap.build_transfer_capped_graph(bus_graph)
    layered.add_node("__src__")
    layered.add_node("__dst__")
    for s, w in src:
        layered.add_edge("__src__", (s, 0), weight=w, kind="walk")
    for s, w in dst:
        for k in range(ap.MAX_TRANSFERS + 1):
            layered.add_edge((s, k), "__dst__", weight=w, kind="walk")
    legs = ap.transit_legs(layered, src, dst)
    if legs is None:
        print(f"path: NO PATH within {ap.MAX_TRANSFERS} transfers")
        continue
    _, path = nx.single_source_dijkstra(layered, "__src__", "__dst__", weight="weight")
    print(
        f"total {legs['total_m']:.0f} m | ride {legs['ride_m']:.0f} m | "
        f"walk {legs['walk_m']:.0f} m | transfers {legs['transfers']}"
    )

    def stop_label(node):
        if isinstance(node, tuple):
            return names.get(node[0], node[0])
        return node

    print("path legs:")
    for u, v in zip(path[:-1], path[1:]):
        e = layered[u][v]
        label = {"ride": "RIDE", "transfer": "WALK-XFER", "walk": "WALK"}[e["kind"]]
        print(f"   {label} {e['weight']:.0f} m: {stop_label(u)!r} -> {stop_label(v)!r}")
